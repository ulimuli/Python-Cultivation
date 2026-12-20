// Daily convoy feeding without a Python call per carried specimen.
#pragma once
namespace cargo_feed {
using namespace economy_packet;
struct Food {Ref name;I before,after;Food(Ref&& n,I amount):name(std::move(n)),before(amount),after(amount){}};
struct Worm {Ref id;I count,need,missed,grace;bool hungry,dead=false;size_t food;Worm(Ref&& key):id(std::move(key)){};};
static Ref indexed_value(PyObject* mapping,PyObject* key){return Ref(PyObject_GetItem(mapping,key));}
static I seconds(PyObject* feeding,const char* name){
    Ref value=item(feeding,name);double hours=PyFloat_AsDouble(value.p);if(PyErr_Occurred())throw Error();
    double secs=bounded(hours*3600);need(secs>=0&&std::trunc(secs)==secs);return static_cast<I>(secs);
}
static PyObject* run(PyObject* shipment,PyObject* indexed,I now){
    Ref stock=item(shipment,"gu_cargo"),hunger=item(shipment,"gu_hunger"),cargo=item(shipment,"cargo");
    need(PyDict_Check(stock.p)&&PyDict_Check(hunger.p)&&PyDict_Check(cargo.p));
    I previous=integer_item(shipment,"cargo_clock");need(now>=previous&&previous>=0);
    Ref names(PyDict_New());std::vector<Food> foods;std::vector<Worm> worms;
    I quantity=0;PyObject *key,*value;Py_ssize_t position=0;
    while(PyDict_Next(cargo.p,&position,&key,&value))quantity=sum(quantity,nonnegative(read_int(value)));
    position=0;
    while(PyDict_Next(stock.p,&position,&key,&value)){
        Ref row=indexed_value(indexed,key);need(PyTuple_Check(row.p)&&PyTuple_GET_SIZE(row.p)==2);
        PyObject* definition=PyTuple_GET_ITEM(row.p,0),*name=PyTuple_GET_ITEM(row.p,1);
        Ref feeding=item(definition,"feeding");I interval=seconds(feeding.p,"interval_hours");need(interval>0);
        Worm worm(hold(key));worm.count=nonnegative(read_int(value));worm.need=product(now/interval-previous/interval,worm.count);
        worm.grace=seconds(feeding.p,"grace_hours");PyObject* missed=PyDict_GetItemWithError(hunger.p,key);
        if(!missed&&PyErr_Occurred())throw Error();worm.hungry=missed&&missed!=Py_None;
        worm.missed=worm.hungry?read_int(missed):product(sum(previous/interval,1),interval);
        PyObject* known=PyDict_GetItemWithError(names.p,name);if(!known&&PyErr_Occurred())throw Error();
        if(known)worm.food=static_cast<size_t>(read_int(known));
        else{
            worm.food=foods.size();PyObject* held=PyDict_GetItemWithError(cargo.p,name);if(!held&&PyErr_Occurred())throw Error();
            foods.emplace_back(hold(name),held?nonnegative(read_int(held)):0);Ref index=number(static_cast<I>(worm.food));put_index(names.p,name,index.p);
        }
        worms.push_back(std::move(worm));
    }
    for(auto& worm:worms){
        auto& food=foods[worm.food];
        if(worm.need){
            if(food.after>=worm.need){food.after-=worm.need;quantity-=worm.need;worm.hungry=false;}
            else worm.hungry=true;
        }
        worm.dead=worm.hungry&&now>=sum(worm.missed,worm.grace);
    }
    for(auto& food:foods)if(food.after!=food.before){Ref amount=number(food.after);put_index(cargo.p,food.name.p,amount.p);}
    for(auto& worm:worms){
        if(worm.dead){if(PyDict_DelItem(stock.p,worm.id.p)<0)throw Error();}
        if(worm.dead||!worm.hungry){
            int present=PyDict_Contains(hunger.p,worm.id.p);if(present<0)throw Error();
            if(present&&PyDict_DelItem(hunger.p,worm.id.p)<0)throw Error();
        }else{Ref missed=number(worm.missed);put_index(hunger.p,worm.id.p,missed.p);}
    }
    Ref clock=number(now),total=number(quantity);put(shipment,"cargo_clock",clock.p);put(shipment,"quantity",total.p);Py_RETURN_NONE;
}
}
static PyObject* py_cargo_feed(PyObject*,PyObject* args){
    PyObject *shipment,*indexed,*now_value;if(!PyArg_ParseTuple(args,"OOO",&shipment,&indexed,&now_value))return nullptr;
    I now;if(!integer(now_value,now)){if(PyErr_Occurred())return nullptr;Py_RETURN_NOTIMPLEMENTED;}
    try{return cargo_feed::run(shipment,indexed,now);}catch(const economy_packet::Unsupported&){Py_RETURN_NOTIMPLEMENTED;}
    catch(const market_flow::Error&){return nullptr;}catch(const std::bad_alloc&){return PyErr_NoMemory();}
}
