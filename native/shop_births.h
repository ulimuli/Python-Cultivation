// Individual Gu births from finite resource progress. The entire integer packet
// is validated before any ledger changes; large integers use the Python path.
#pragma once
#include <vector>
namespace shop_births {
using namespace market_flow;
struct Specimen { PyObject* id; I stock,wild; bool newly_stocked; };
struct Habitat { PyObject* name; I remainder,births; bool produced; std::vector<Specimen> specimens; };
static bool read(PyObject* value,I& out) { return value && integer(value,out) && out>=0; }
static I mod(I x,I n) { I r=x%n;return r<0?r+n:r; }
static PyObject* apply(PyObject* args) {
    PyObject *progress,*record,*plans,*now;
    if(!PyArg_ParseTuple(args,"OOOO",&progress,&record,&plans,&now))return nullptr;
    if(!PyDict_Check(progress)||!PyDict_Check(record)||!PyLong_Check(now))Py_RETURN_NOTIMPLEMENTED;
    Ref rows(PySequence_Fast(plans,"Birth habitats must be a sequence"));
    if(!rows.p)throw Error();
    Ref stock=item(record,"stock"),wild=item(record,"wild"),births=item(record,"births");
    Ref clocks=item(record,"feeding_clock"),hunger=item(record,"hungry_since");
    if(!PyDict_Check(stock.p)||!PyDict_Check(wild.p)||!PyDict_Check(births.p))Py_RETURN_NOTIMPLEMENTED;
    std::vector<Habitat> habitats;
    for(Py_ssize_t row=0;row<PySequence_Fast_GET_SIZE(rows.p);++row) {
        PyObject* plan=PySequence_Fast_GET_ITEM(rows.p,row);
        if(!PyTuple_Check(plan)||PyTuple_GET_SIZE(plan)!=4)Py_RETURN_NOTIMPLEMENTED;
        PyObject* name=PyTuple_GET_ITEM(plan,0),*ids=PyTuple_GET_ITEM(plan,1);
        I units,offset,amount;
        if(!read(PyTuple_GET_ITEM(plan,2),units)||!units||!read(PyTuple_GET_ITEM(plan,3),offset)||
           !read(PyDict_GetItemWithError(progress,name),amount)) {
            if(PyErr_Occurred())throw Error();Py_RETURN_NOTIMPLEMENTED;
        }
        Ref sequence(PySequence_Fast(ids,"Habitat definitions must be a sequence"));
        if(!sequence.p)throw Error();
        I n=PySequence_Fast_GET_SIZE(sequence.p),total=amount/units,start=0,end=0;
        if(n<=0||offset>=n)Py_RETURN_NOTIMPLEMENTED;
        Habitat habitat{name,amount%units,0,total!=0,{}};
        if(total) {
            PyObject* old=PyDict_GetItemWithError(births.p,name);
            if((old&&!read(old,start))||!add(start,total,end)) {
                if(PyErr_Occurred())throw Error();Py_RETURN_NOTIMPLEMENTED;
            }
            habitat.births=end;
            I inverse=0;
            if(n%5)for(I k=1;k<5;++k)if((n%5)*k%5==1){inverse=k;break;}
            for(I index=0;index<n;++index) {
                PyObject* id=PySequence_Fast_GET_ITEM(sequence.p,index);
                I first,old_stock,old_wild;
                if(!add(start,mod(mod(index-offset,n)-mod(start,n),n),first)||
                   !read(PyDict_GetItemWithError(stock.p,id),old_stock)||
                   !read(PyDict_GetItemWithError(wild.p,id),old_wild)) {
                    if(PyErr_Occurred())throw Error();Py_RETURN_NOTIMPLEMENTED;
                }
                I count=first<end?(end-1-first)/n+1:0,wild_count=0;
                if(inverse) {
                    I advance,wild_first,period;
                    if(!mul(n,mod((4-first%5)*inverse,5),advance)||!add(first,advance,wild_first)||
                       !mul(n,5,period))Py_RETURN_NOTIMPLEMENTED;
                    wild_count=wild_first<end?(end-1-wild_first)/period+1:0;
                } else if(first%5==4)wild_count=count;
                I captive=count-wild_count,stock_after,wild_after;
                if(!add(old_stock,captive,stock_after)||!add(old_wild,wild_count,wild_after))Py_RETURN_NOTIMPLEMENTED;
                habitat.specimens.push_back({id,stock_after,wild_after,captive>0&&old_stock==0});
            }
        }
        habitats.push_back(std::move(habitat));
    }
    for(const Habitat& habitat:habitats) {
        Ref remainder=number(habitat.remainder);put_index(progress,habitat.name,remainder.p);
        if(!habitat.produced)continue;
        for(const Specimen& specimen:habitat.specimens) {
            if(specimen.newly_stocked) {
                if(PyObject_SetItem(clocks.p,specimen.id,now)<0||PyObject_SetItem(hunger.p,specimen.id,Py_None)<0)throw Error();
            }
            Ref stock_after=number(specimen.stock),wild_after=number(specimen.wild);
            if(PyObject_SetItem(stock.p,specimen.id,stock_after.p)<0||PyObject_SetItem(wild.p,specimen.id,wild_after.p)<0)throw Error();
        }
        Ref born=number(habitat.births);put_index(births.p,habitat.name,born.p);
    }
    Py_RETURN_NONE;
}
}
static PyObject* py_shop_births(PyObject*,PyObject* args) {
    try{return shop_births::apply(args);}
    catch(const market_flow::Error&){return nullptr;}
    catch(const std::bad_alloc&){return PyErr_NoMemory();}
}
