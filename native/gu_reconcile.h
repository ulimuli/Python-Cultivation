// Intersect ownership with living IDs without materializing every mapping key
// through Python. Cohort and owner geometry remain exact integer intervals.
#pragma once
namespace gu_reconcile {
using namespace economy_packet;
struct Cohort {I first,end;bool gu;};
struct Cut {PyObject* band;I first,count;bool reuse=false;};
static PyObject* intersect(PyObject* ordered,PyObject* population,bool reuse=false){
    Ref source(PySequence_Fast(population,"Cohorts must be a sequence"));if(!source.p)throw Error();
    if(!PyList_Check(ordered))Py_RETURN_NOTIMPLEMENTED;
    std::vector<Cohort> cohorts;I previous=0;
    cohort_fields::Slots fields;fields.reset(PySequence_Fast_GET_SIZE(source.p)?PySequence_Fast_GET_ITEM(source.p,0):nullptr);
    for(Py_ssize_t i=0;i<PySequence_Fast_GET_SIZE(source.p);++i){
        PyObject* object=PySequence_Fast_GET_ITEM(source.p,i);
        using F=cohort_fields::Slots;
        I first=nonnegative(read_int(fields.get(object,F::FIRST).p)),count=nonnegative(read_int(fields.get(object,F::COUNT).p));
        need(first>=previous);I end=sum(first,count);previous=end;
        cohorts.push_back({first,end,read_int(fields.get(object,F::RANK).p)!=0});
    }
    for(Py_ssize_t i=0;i<PyList_GET_SIZE(ordered);++i)if(!roster_kernel::ordinary_band(PyList_GET_ITEM(ordered,i)))Py_RETURN_NOTIMPLEMENTED;
    std::vector<Cut> cuts;size_t cursor=0;
    for(Py_ssize_t i=0;i<PyList_GET_SIZE(ordered);++i){
        PyObject* band=PyList_GET_ITEM(ordered,i);
        I first=nonnegative(integer_item(band,"first")),end=sum(first,nonnegative(integer_item(band,"count")));
        while(cursor<cohorts.size()&&cohorts[cursor].end<=first)++cursor;
        size_t begin=cuts.size();
        for(size_t j=cursor;j<cohorts.size()&&cohorts[j].first<end;++j){
            const auto& cohort=cohorts[j];I left=std::max(first,cohort.first),right=std::min(end,cohort.end);
            if(!cohort.gu||left>=right)continue;
            cuts.push_back({band,left,right-left});
        }
        if(reuse&&cuts.size()==begin+1)cuts.back().reuse=true;
    }
    Ref kept(PyList_New(0));
    // All geometry/overflow checks precede in-place mutation. A single live
    // intersection can retain its existing tracked range and shared clock;
    // actual splits still materialize independent value records.
    for(const auto& cut:cuts){
            Ref row=cut.reuse?hold(cut.band):raw_dict_copy(cut.band);
            Ref start=number(cut.first),count=number(cut.count);
            put(row.p,"first",start.p);put(row.p,"count",count.p);
            Ref clock=gu_compact::clock(cut.band);
            if(!cut.reuse&&clock.p!=Py_None){
                Ref next=attr(clock.p,"next_feed"),missed=attr(clock.p,"missed_since"),dead=attr(clock.p,"dead");
                put(row.p,"next_feed",next.p);put(row.p,"missed_since",missed.p);put(row.p,"dead",dead.p);
            }
            if(PyList_Append(kept.p,row.p)<0)throw Error();
    }
    return kept.take();
}
static PyObject* materials(PyObject* owner,PyObject* bands){
    if(!PyList_Check(bands))Py_RETURN_NOTIMPLEMENTED;
    for(Py_ssize_t i=0;i<PyList_GET_SIZE(bands);++i)if(!roster_kernel::ordinary_band(PyList_GET_ITEM(bands,i)))Py_RETURN_NOTIMPLEMENTED;
    Ref seen(PySet_New(nullptr)),market=attr(owner,"market"),goods=attr(market.p,"goods"),material=attr(owner,"material");
    for(Py_ssize_t i=0;i<PyList_GET_SIZE(bands);++i){
        PyObject* band=PyList_GET_ITEM(bands,i);Ref path=item(band,"path"),rank=item(band,"rank"),rarity=item(band,"rarity");
        Ref key(PyTuple_Pack(3,path.p,rank.p,rarity.p));int present=PySet_Contains(seen.p,key.p);if(present<0)throw Error();
        if(present)continue;if(PySet_Add(seen.p,key.p)<0)throw Error();
        Ref entry=call(material.p,{band}),name=item(entry.p,"item");present=PyDict_Contains(goods.p,name.p);
        if(present<0)throw Error();if(!present)put_index(goods.p,name.p,entry.p);
    }
    Py_RETURN_NONE;
}
}
static PyObject* py_intersect_gu_ranges(PyObject*,PyObject* args){
    PyObject *bands,*cohorts;int reuse=0;if(!PyArg_ParseTuple(args,"OO|p",&bands,&cohorts,&reuse))return nullptr;
    try{return gu_reconcile::intersect(bands,cohorts,reuse!=0);}catch(const economy_packet::Unsupported&){Py_RETURN_NOTIMPLEMENTED;}
    catch(const market_flow::Error&){return nullptr;}catch(const std::bad_alloc&){return PyErr_NoMemory();}
}
static PyObject* py_ensure_gu_materials(PyObject*,PyObject* args){
    PyObject *owner,*bands;if(!PyArg_ParseTuple(args,"OO",&owner,&bands))return nullptr;
    try{return gu_reconcile::materials(owner,bands);}catch(const economy_packet::Unsupported&){Py_RETURN_NOTIMPLEMENTED;}
    catch(const market_flow::Error&){return nullptr;}catch(const std::bad_alloc&){return PyErr_NoMemory();}
}
