// Sparse, canonically ordered shop feeding. Public count and clock writes use
// mapping operations so the live-stock index and explicit edit epochs survive.
#pragma once
namespace shop_flow {
using namespace market_flow;

static PyObject* feed(PyObject* args) {
    PyObject *goods,*record,*definitions,*identifiers,*now;
    if (!PyArg_ParseTuple(args,"OOOOO",&goods,&record,&definitions,&identifiers,&now)) return nullptr;
    if (!PyDict_Check(goods) || !PyDict_Check(record) || !PyDict_Check(definitions) || !PyLong_Check(now))
        { Py_RETURN_NOTIMPLEMENTED; }
    Ref sequence(PySequence_Fast(identifiers,"Active shop specimens must be a sequence"));
    if (!sequence.p) throw Error();
    Ref stock=item(record,"stock"), hunger=item(record,"hungry_since"), clocks=item(record,"feeding_clock");
    Ref hour=number(3600), zero=number(0);
    for (Py_ssize_t i=0;i<PySequence_Fast_GET_SIZE(sequence.p);++i) {
        PyObject* ident=PySequence_Fast_GET_ITEM(sequence.p,i);
        Ref pair=indexed(definitions,ident);
        if (!PyTuple_Check(pair.p) || PyTuple_GET_SIZE(pair.p)!=2) {
            PyErr_SetString(PyExc_ValueError,"Invalid shop feeding definition"); throw Error();
        }
        PyObject* definition=PyTuple_GET_ITEM(pair.p,0);
        PyObject* name=PyTuple_GET_ITEM(pair.p,1);
        Ref feeding=item(definition,"feeding"), hours=item(feeding.p,"interval_hours");
        Ref seconds=times(hours.p,hour.p), interval(PyNumber_Long(seconds.p));
        Ref clock=indexed(clocks.p,ident), elapsed=minus(now,clock.p);
        Ref meals=floor_divide(elapsed.p,interval.p), count=indexed(stock.p,ident);
        int due=PyObject_IsTrue(meals.p);
        if (due<0) throw Error();
        if (due) {
            Ref need=times(count.p,meals.p);
            int owners=PyObject_IsTrue(count.p);
            if (owners<0) throw Error();
            PyObject* food=owners?PyDict_GetItemWithError(goods,name):nullptr;
            if (!food && PyErr_Occurred()) throw Error();
            bool fed=!owners;
            if (food) {
                Ref amount=item(food,"amount");
                if (compare(amount.p,need.p,Py_GE)) {
                    Ref remaining=minus(amount.p,need.p);
                    put(food,"amount",remaining.p); fed=true;
                }
            }
            if (fed) {
                if (PyObject_SetItem(hunger.p,ident,Py_None)<0) throw Error();
            } else {
                Ref missed=indexed(hunger.p,ident);
                if (missed.p==Py_None) {
                    Ref first_due=plus(clock.p,interval.p);
                    if (PyObject_SetItem(hunger.p,ident,first_due.p)<0) throw Error();
                }
            }
            Ref advance=times(meals.p,interval.p), settled=plus(clock.p,advance.p);
            if (PyObject_SetItem(clocks.p,ident,settled.p)<0) throw Error();
        }
        Ref missed=indexed(hunger.p,ident);
        if (missed.p!=Py_None) {
            Ref grace_hours=item(feeding.p,"grace_hours"), grace=times(grace_hours.p,hour.p);
            Ref expires=plus(missed.p,grace.p);
            if (compare(now,expires.p,Py_GE)) {
                if (PyObject_SetItem(stock.p,ident,zero.p)<0 || PyObject_SetItem(hunger.p,ident,Py_None)<0)
                    throw Error();
            }
        }
    }
    set(clocks.p,"now",now);
    Py_RETURN_NONE;
}
}

static PyObject* py_shop_feed(PyObject*,PyObject* args) {
    try { return shop_flow::feed(args); }
    catch (const market_flow::Error&) { return nullptr; }
    catch (const std::bad_alloc&) { return PyErr_NoMemory(); }
}
