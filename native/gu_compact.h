// Structural range maintenance only: no feeding, deaths or money are resolved.
#pragma once
namespace gu_compact {
using namespace market_flow;
static bool key_is(PyObject* key,const char* value){return PyUnicode_CompareWithASCIIString(key,value)==0;}
static Ref field(PyObject* row,PyObject* clock,PyObject* key){
    if(clock!=Py_None&&(key_is(key,"next_feed")||key_is(key,"missed_since")||key_is(key,"dead")))
        return Ref(PyObject_GetAttr(clock,key));
    PyObject* value=PyDict_GetItemWithError(row,key);
    if(!value){if(!PyErr_Occurred())PyErr_SetObject(PyExc_KeyError,key);throw Error();}
    return hold(value);
}
static Ref clock(PyObject* row){
    return !std::strcmp(Py_TYPE(row)->tp_name,"_Band")?attr(row,"_clock"):hold(Py_None);
}
static bool equal(PyObject* left,PyObject* right,bool dynamic){
    Ref a=dynamic?clock(left):hold(Py_None),b=dynamic?clock(right):hold(Py_None);
    PyObject *key,*value;Py_ssize_t position=0;
    while(PyDict_Next(right,&position,&key,&value)){
        if(key_is(key,"first")||key_is(key,"count"))continue;
        if(!dynamic&&(key_is(key,"next_feed")||key_is(key,"missed_since")||key_is(key,"dead")))continue;
        Ref l=field(left,a.p,key),r=field(right,b.p,key);
        int same=PyObject_RichCompareBool(l.p,r.p,Py_EQ);
        if(same<0)throw Error();if(!same)return false;
    }
    return true;
}
static bool contiguous(PyObject* left,PyObject* right){
    Ref first=item(left,"first"),count=item(left,"count"),end=plus(first.p,count.p),next=item(right,"first");
    return compare(end.p,next.p,Py_EQ);
}
static PyObject* run(PyObject* input){
    if(!PyList_Check(input))Py_RETURN_NOTIMPLEMENTED;
    // Reject arbitrary mappings before making any canonical mutation.
    for(Py_ssize_t i=0;i<PyList_GET_SIZE(input);++i){
        PyObject* row=PyList_GET_ITEM(input,i);
        if(!roster_kernel::ordinary_band(row))Py_RETURN_NOTIMPLEMENTED;
        PyObject *key,*value;Py_ssize_t position=0;
        while(PyDict_Next(row,&position,&key,&value))if(!PyUnicode_Check(key))Py_RETURN_NOTIMPLEMENTED;
        PyObject* first=PyDict_GetItemString(row,"first"),*count=PyDict_GetItemString(row,"count");
        if(!first||!count||!PyLong_CheckExact(first)||!PyLong_CheckExact(count))Py_RETURN_NOTIMPLEMENTED;
    }
    Ref rows(PyList_New(0)),pairs(PyList_New(0));
    for(Py_ssize_t i=0;i<PyList_GET_SIZE(input);++i){
        PyObject* row=PyList_GET_ITEM(input,i);Py_ssize_t size=PyList_GET_SIZE(rows.p);
        PyObject* previous=size?PyList_GET_ITEM(rows.p,size-1):nullptr;
        if(previous&&contiguous(previous,row)&&equal(previous,row,true)){
            Ref a=item(previous,"count"),b=item(row,"count"),count=plus(a.p,b.p);
            if(PyMapping_SetItemString(previous,"count",count.p)<0)throw Error();
        }else if(PyList_Append(rows.p,row)<0)throw Error();
    }
    for(Py_ssize_t i=1;i<PyList_GET_SIZE(rows.p);++i){
        PyObject* previous=PyList_GET_ITEM(rows.p,i-1),*row=PyList_GET_ITEM(rows.p,i);
        if(contiguous(previous,row)&&equal(previous,row,false)){
            Ref pair(PyTuple_Pack(2,previous,row));if(PyList_Append(pairs.p,pair.p)<0)throw Error();
        }
    }
    Ref tuple(PyList_AsTuple(pairs.p));return PyTuple_Pack(2,rows.p,tuple.p);
}
}
static PyObject* py_compact_gu_bands(PyObject*,PyObject* input){
    try{return gu_compact::run(input);}catch(const market_flow::Error&){return nullptr;}
    catch(const std::bad_alloc&){return PyErr_NoMemory();}
}
