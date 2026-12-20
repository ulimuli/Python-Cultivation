// Build ownership indexes in one pass after structural changes. Shared clocks
// remain editable through the existing tracked Python mapping interface.
#pragma once
namespace gu_index {
using namespace economy_packet;
struct Group {Ref clock;I count=0;bool primary=false;explicit Group(Ref&& value):clock(std::move(value)){};};
static PyObject* run(PyObject* owner,PyObject* ordered){
    if(!ordinary_methods(owner,"ResidentGu",{"material_name","_ensure_schedules"}))Py_RETURN_NOTIMPLEMENTED;
    Ref compact(gu_compact::run(ordered));if(!compact.p||compact.p==Py_NotImplemented)return compact.take();
    PyObject* source=PyTuple_GET_ITEM(compact.p,0);
    PyObject* module=PyDict_GetItemString(PyImport_GetModuleDict(),"resident_gu");need(module!=nullptr);
    Ref band_class=attr(module,"_Band"),schedule_class=attr(module,"_Schedule"),material=attr(owner,"material_name");
    Ref rows(PyList_New(0)),primary(PyList_New(0)),starts(PyList_New(0)),slots(PyDict_New()),
        signature(PyList_New(0)),pairs(PyList_New(0)),schedules(PyList_New(0)),lookup(PyDict_New());
    Ref first_key(PyUnicode_InternFromString("first")),count_key(PyUnicode_InternFromString("count")),
        slot_key(PyUnicode_InternFromString("slot")),template_key(PyUnicode_InternFromString("template")),
        path_key(PyUnicode_InternFromString("path")),rank_key(PyUnicode_InternFromString("rank")),
        rarity_key(PyUnicode_InternFromString("rarity")),next_key(PyUnicode_InternFromString("next_feed")),
        missed_key(PyUnicode_InternFromString("missed_since")),dead_key(PyUnicode_InternFromString("dead"));
    std::vector<Group> groups;
    for(Py_ssize_t i=0;i<PyList_GET_SIZE(source);++i){
        PyObject* old=PyList_GET_ITEM(source,i);Ref old_clock=gu_compact::clock(old),band;
        bool reuse=!std::strcmp(Py_TYPE(old)->tp_name,"_Band");
        if(reuse){Ref known=attr(old,"_owner");reuse=known.p==owner;}
        if(reuse)band=hold(old);
        else{
            Ref values=raw_dict_copy(old);
            if(old_clock.p!=Py_None){
                Ref next=attr(old_clock.p,"next_feed"),missed=attr(old_clock.p,"missed_since"),dead=attr(old_clock.p,"dead");
                put(values.p,"next_feed",next.p);put(values.p,"missed_since",missed.p);put(values.p,"dead",dead.p);
            }
            band=call(band_class.p,{values.p,owner});
        }
        Ref first=item(band.p,"first"),count=item(band.p,"count"),slot=item(band.p,"slot"),
            type=item(band.p,"template"),path=item(band.p,"path"),rank=item(band.p,"rank"),rarity=item(band.p,"rarity");
        Ref clock=gu_compact::clock(band.p),next=gu_compact::field(band.p,clock.p,next_key.p),
            missed=gu_compact::field(band.p,clock.p,missed_key.p),dead=gu_compact::field(band.p,clock.p,dead_key.p);
        Ref key(PyTuple_Pack(7,type.p,path.p,rank.p,rarity.p,next.p,missed.p,dead.p));
        PyObject* known=PyDict_GetItemWithError(lookup.p,key.p);if(!known&&PyErr_Occurred())throw Error();
        size_t index;
        if(known)index=static_cast<size_t>(read_int(known));
        else{
            index=groups.size();Ref name=call(material.p,{band.p}),value=number(static_cast<I>(index));
            Ref schedule=call(schedule_class.p,{band.p,name.p});groups.emplace_back(std::move(schedule));
            put_index(lookup.p,key.p,value.p);
        }
        auto& group=groups[index];group.count=sum(group.count,nonnegative(read_int(count.p)));
        bool main=read_int(slot.p)==0;group.primary|=main;
        set(band.p,"_clock",group.clock.p);
        if(PyList_Append(rows.p,band.p)<0)throw Error();
        if(main){
            Ref member(PyTuple_Pack(5,first.p,count.p,rank.p,dead.p,missed.p==Py_None?Py_False:Py_True));
            if(PyList_Append(primary.p,band.p)<0||PyList_Append(starts.p,first.p)<0||PyList_Append(signature.p,member.p)<0)throw Error();
        }
        PyObject* known_slot=PyDict_GetItemWithError(slots.p,slot.p);if(!known_slot&&PyErr_Occurred())throw Error();
        Ref pair;
        if(known_slot)pair=hold(known_slot);
        else{Ref firsts(PyList_New(0)),members(PyList_New(0));pair=Ref(PyTuple_Pack(2,firsts.p,members.p));put_index(slots.p,slot.p,pair.p);}
        if(PyList_Append(PyTuple_GET_ITEM(pair.p,0),first.p)<0||PyList_Append(PyTuple_GET_ITEM(pair.p,1),band.p)<0)throw Error();
        if(i){PyObject* previous=PyList_GET_ITEM(rows.p,i-1);
            if(gu_compact::contiguous(previous,band.p)&&gu_compact::equal(previous,band.p,false)){
                Ref neighbors(PyTuple_Pack(2,previous,band.p));if(PyList_Append(pairs.p,neighbors.p)<0)throw Error();
            }
        }
    }
    for(auto& group:groups){Ref count=number(group.count);set(group.clock.p,"count",count.p);set(group.clock.p,"primary",group.primary?Py_True:Py_False);
        if(PyList_Append(schedules.p,group.clock.p)<0)throw Error();}
    Ref signature_tuple(PyList_AsTuple(signature.p)),pairs_tuple(PyList_AsTuple(pairs.p)),schedules_tuple(PyList_AsTuple(schedules.p));
    return PyTuple_Pack(7,rows.p,primary.p,starts.p,slots.p,signature_tuple.p,pairs_tuple.p,schedules_tuple.p);
}
}
static PyObject* py_reindex_gu(PyObject*,PyObject* args){
    PyObject *owner,*ordered;if(!PyArg_ParseTuple(args,"OO",&owner,&ordered))return nullptr;
    try{return gu_index::run(owner,ordered);}catch(const economy_packet::Unsupported&){Py_RETURN_NOTIMPLEMENTED;}
    catch(const market_flow::Error&){return nullptr;}catch(const std::bad_alloc&){return PyErr_NoMemory();}
}
