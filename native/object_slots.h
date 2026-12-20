// Validated ordinary member slots avoid shared descriptor traffic. The live
// type version invalidates this view on class edits; custom hooks/properties
// retain Python attribute semantics. Values always retain strong references.
#pragma once
#include <array>
#include <cstring>
namespace object_fields {
using namespace market_flow;
template<size_t N> struct Slots {
    const char* class_name;
    std::array<const char*,N> names;
    Ref type;
    std::array<PyMemberDef*,N> members{};
    unsigned int version=0;
    Slots(const char* cls,std::array<const char*,N> fields):class_name(cls),names(fields){}
    void reset(PyObject* object){
        type=Ref();version=0;members.fill(nullptr);
        if(!object)return;
        PyTypeObject* cls=Py_TYPE(object);
        if(std::strcmp(cls->tp_name,class_name)||cls->tp_getattro!=PyObject_GenericGetAttr)return;
        type=hold(reinterpret_cast<PyObject*>(cls));
        for(size_t i=0;i<N;++i){
            Ref key=field(names[i]);PyObject* descriptor=PyDict_GetItemWithError(cls->tp_dict,key.p);
            if(!descriptor&&PyErr_Occurred())throw Error();
            if(!descriptor||Py_TYPE(descriptor)!=&PyMemberDescr_Type||PyDescr_TYPE(descriptor)!=cls)return;
            auto* member=reinterpret_cast<PyMemberDescrObject*>(descriptor)->d_member;
            if(member->type!=Py_T_OBJECT_EX||member->flags&(Py_RELATIVE_OFFSET|Py_AUDIT_READ)||
               member->offset<static_cast<Py_ssize_t>(sizeof(PyObject))||member->offset%alignof(PyObject*)!=0||
               member->offset+static_cast<Py_ssize_t>(sizeof(PyObject*))>cls->tp_basicsize)return;
            members[i]=member;
        }
        version=cls->tp_version_tag;
    }
    bool matches(PyObject* object)const {
        return version&&reinterpret_cast<PyObject*>(Py_TYPE(object))==type.p&&Py_TYPE(object)->tp_version_tag==version;
    }
    Ref get(PyObject* object,size_t key)const {
        if(matches(object)){
            PyObject* value=*reinterpret_cast<PyObject**>(reinterpret_cast<char*>(object)+members[key]->offset);
            if(value)return hold(value);
        }
        return attr(object,names[key]);
    }
    void put(PyObject* object,size_t key,PyObject* value,bool generic=false)const {
        if(matches(object)&&(generic||Py_TYPE(object)->tp_setattro==PyObject_GenericSetAttr)){
            if(PyMember_SetOne(reinterpret_cast<char*>(object),members[key],value)<0)throw Error();
        }else if(generic){Ref name=field(names[key]);if(PyObject_GenericSetAttr(object,name.p,value)<0)throw Error();}
        else set(object,names[key],value);
    }
};
}
