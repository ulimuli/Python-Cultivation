// One bounded monthly-price return purchase, in the original candidate order.
// Capture and calculate before committing any material, cargo or money.
#pragma once
namespace monthly_trade {
using namespace economy_packet;
struct Row {
    Ref name,entry;I stock,carried,limit,shortage,price,bid,quantity=0,after=0;
    double margin;
    Row(PyObject* key,PyObject* value):name(hold(key)),entry(hold(value)){}
};
static I lookup(PyObject* mapping,PyObject* key){
    need(PyDict_Check(mapping));PyObject* value=PyDict_GetItemWithError(mapping,key);
    if(!value&&PyErr_Occurred())throw Error();return value?nonnegative(read_int(value)):0;
}
static PyObject* run(PyObject* market,PyObject* home,PyObject* shipment,PyObject* needs,
                     PyObject* reserves,PyObject* incoming,bool city,I risk){
    trade_kernel::Context source(market),target(home);
    need(source.book.p!=Py_None&&target.book.p!=Py_None&&risk>=0);
    Ref cargo=item(shipment,"cargo");I capacity=nonnegative(integer_item(shipment,"capacity")),carried=0;
    PyObject *name,*entry;Py_ssize_t at=0;
    while(PyDict_Next(cargo.p,&at,&name,&entry))carried=sum(carried,nonnegative(read_int(entry)));
    I room=std::max<I>(0,capacity-carried);
    double wallet=read_money(item(shipment,"purse").p),coins=read_money(attr(market,"coins").p),
        purchased=read_money(item(shipment,"purchase_cost").p),fee=read_money(item(shipment,"fee").p);
    I bought=nonnegative(integer_item(shipment,"bought"));
    double premium=1.08+std::min(.2,static_cast<double>(risk)/500),freight=fee/std::max<I>(1000,capacity/4);
    std::vector<Row> rows;at=0;
    while(PyDict_Next(source.goods.p,&at,&name,&entry)){
        Ref category=item(entry,"category");
        if(!city&&!compare(category.p,source.specialty,Py_EQ)&&PyUnicode_CompareWithASCIIString(name,"Normal Common Food path materials"))continue;
        PyObject* destination=PyDict_GetItemWithError(target.goods.p,name);
        if(!destination){if(PyErr_Occurred())throw Error();throw Unsupported();}
        auto buy=source.curve(name,entry,true),sell=target.curve(name,destination,false);
        need(buy.boundary==-1&&sell.boundary==-1&&buy.floor_price>0);
        Row row(name,entry);row.stock=nonnegative(integer_item(entry,"amount"));
        row.carried=lookup(cargo.p,name);I home_stock=nonnegative(integer_item(destination,"amount"));
        I spare=std::max<I>(0,row.stock-lookup(reserves,name));
        row.shortage=std::max<I>(0,sum(sum(sum(lookup(needs,name),-home_stock),-row.carried),-lookup(incoming,name)));
        I buffer=std::max<I>(0,sum(sum(sell.target,-home_stock),-row.carried));
        row.limit=std::min({spare,std::max(row.shortage,buffer),room});
        row.price=buy.floor_price;row.bid=sell.floor_price;
        row.margin=trade_kernel::price(home_stock,sell)-trade_kernel::price(row.stock,buy);
        rows.push_back(std::move(row));
    }
    std::stable_sort(rows.begin(),rows.end(),[](const Row& a,const Row& b){
        if(bool(a.shortage)!=bool(b.shortage))return bool(a.shortage)>bool(b.shortage);
        if(a.margin!=b.margin)return a.margin>b.margin;
        int order=PyUnicode_Compare(a.name.p,b.name.p);if(order==-1&&PyErr_Occurred())throw Error();return order<0;
    });
    for(auto& row:rows){
        if(row.limit<=0)continue;
        I profitable=static_cast<double>(row.bid)/1000000.0>=static_cast<double>(row.price)/1000000.0*premium+freight?row.limit:0;
        I limit=std::min({row.limit,std::max(std::min(row.shortage,row.limit),profitable),row.stock,room});
        row.quantity=std::min(limit,micros(wallet)/row.price);need(row.quantity>=0);
        if(!row.quantity)continue;
        I cost=product(row.quantity,row.price);double paid=stones(cost);
        wallet=money_value(bounded(wallet-paid));coins=money_value(bounded(coins+paid));need(wallet>=0);
        purchased=money_value(bounded(purchased+paid));bought=sum(bought,row.quantity);room-=row.quantity;
        row.after=sum(row.carried,row.quantity);
    }
    // No unsupported bounded operation is allowed after this point.
    Ref purse=money_object(wallet),treasury=money_object(coins),cost=money_object(purchased),count=number(bought);
    for(auto& row:rows)if(row.quantity){
        Ref stock=number(row.stock-row.quantity),amount=number(row.after);
        put(row.entry.p,"amount",stock.p);put_index(cargo.p,row.name.p,amount.p);
    }
    put(shipment,"purse",purse.p);put(shipment,"purchase_cost",cost.p);put(shipment,"bought",count.p);set(market,"coins",treasury.p);
    Py_RETURN_NONE;
}
}
static PyObject* py_monthly_return_buy(PyObject*,PyObject* args){
    PyObject *market,*home,*shipment,*needs,*reserves,*incoming;int city;long long risk;
    if(!PyArg_ParseTuple(args,"OOOOOOpL",&market,&home,&shipment,&needs,&reserves,&incoming,&city,&risk))return nullptr;
    try{return monthly_trade::run(market,home,shipment,needs,reserves,incoming,city,risk);}
    catch(const economy_packet::Unsupported&){Py_RETURN_NOTIMPLEMENTED;}
    catch(const trade_kernel::Unsupported&){Py_RETURN_NOTIMPLEMENTED;}
    catch(const trade_kernel::Error&){return nullptr;}
    catch(const market_flow::Error&){return nullptr;}
    catch(const std::bad_alloc&){return PyErr_NoMemory();}
}
