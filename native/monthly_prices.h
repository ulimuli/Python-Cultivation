// One exact price-book construction per settlement month. Transactions keep
// its prices; unusual or overflowing values retain the Python calculation.
#pragma once
namespace monthly_book {
using namespace economy_packet;
static PyObject* run(PyObject* market,PyObject* state){
    Ref goods=attr(market,"goods"),specialty=attr(market,"specialty"),demand=item(state,"demand");
    need(PyDict_Check(goods.p)&&PyDict_Check(demand.p));
    I people=nonnegative(integer_item(state,"people")),capacity=nonnegative(integer_item(state,"capacity")),
        food_target=nonnegative(integer_item(state,"food_target"));bool city=truth(item(state,"city").p);
    need(capacity>=25);Ref result(PyDict_New());PyObject *name,*entry;Py_ssize_t at=0;
    while(PyDict_Next(goods.p,&at,&name,&entry)){
        I rank=nonnegative(integer_item(entry,"rank"));need(rank<=9);
        Ref rarity=item(entry,"rarity"),category=item(entry,"category");
        const char* rare=PyUnicode_AsUTF8(rarity.p);if(!rare)throw Error();
        I divisor=!std::strcmp(rare,"Common")?1:!std::strcmp(rare,"Uncommon")?3:!std::strcmp(rare,"Rare")?8:0;
        need(divisor>0);I scale=10;for(I r=0;r<rank;++r)scale=product(scale,5);
        I baseline=std::max<I>(25,people/scale)/divisor;if(city)baseline=product(baseline,3);
        PyObject* needed=PyDict_GetItemWithError(demand.p,name);if(!needed&&PyErr_Occurred())throw Error();
        I amount=needed?nonnegative(read_int(needed)):0;
        const char* text=PyUnicode_AsUTF8(name);if(!text)throw Error();
        if(!std::strcmp(text,"Normal Common Food path materials"))amount=std::max(amount,food_target);
        I target=std::min(capacity,std::max<I>({25,baseline,amount}));
        Ref base=item(entry,"value");I value=micros(read_money(base.p));
        I stock=nonnegative(integer_item(entry,"amount")),local=compare(category.p,specialty.p,Py_EQ)?9:11;
        I prices[2];
        for(int buying=0;buying<2;++buying){
            I n=product(product(value,local),buying?6:4),d=product(50,target),boundary=product(51,target)/40;
            I floor=std::max<I>(1,sum(product(18,n),1000)/2000);
            if(stock>boundary)prices[buying]=floor;
            else{I raw=product(n,sum(product(3,target),-product(2,stock)));
                prices[buying]=std::max<I>(1,sum(product(2,raw),d)/product(2,d));}
        }
        Ref row(Py_BuildValue("[LLL]",static_cast<long long>(prices[0]),static_cast<long long>(prices[1]),static_cast<long long>(target)));
        put_index(result.p,name,row.p);
    }
    return result.take();
}
}
static PyObject* py_monthly_price_book(PyObject*,PyObject* args){
    PyObject *market,*state;if(!PyArg_ParseTuple(args,"OO",&market,&state))return nullptr;
    try{return monthly_book::run(market,state);}catch(const economy_packet::Unsupported&){Py_RETURN_NOTIMPLEMENTED;}
    catch(const market_flow::Error&){return nullptr;}catch(const std::bad_alloc&){return PyErr_NoMemory();}
}
