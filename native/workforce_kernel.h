// Live primary-Gu availability intersected with immutable demographic ranges.
// All represented residents contribute; no per-person enumeration is needed.
#pragma once
#include <array>
#include <memory>
#include <vector>
namespace workforce_kernel {
using namespace market_flow;
struct Cohort { I first,end,rank; PyObject* job; bool paid; };
struct Geometry {
    std::vector<Cohort> cohorts;
    ~Geometry(){for(auto& cohort:cohorts)Py_DECREF(cohort.job);}
};
constexpr const char* capsule_name="cultivation.workforce.cohorts.v1";
static void destroy(PyObject* capsule) {
    auto* geometry=static_cast<Geometry*>(PyCapsule_GetPointer(capsule,capsule_name));
    if(geometry)delete geometry;
}
static PyObject* pack(PyObject* input) {
    Ref rows(PySequence_Fast(input,"Population cohorts must be a sequence"));
    if(!rows.p)throw Error();
    auto geometry=std::make_unique<Geometry>();
    cohort_fields::Slots fields;fields.reset(PySequence_Fast_GET_SIZE(rows.p)?PySequence_Fast_GET_ITEM(rows.p,0):nullptr);
    I previous=0;
    for(Py_ssize_t i=0;i<PySequence_Fast_GET_SIZE(rows.p);++i) {
        PyObject* object=PySequence_Fast_GET_ITEM(rows.p,i);
        using F=cohort_fields::Slots;
        Ref first=fields.get(object,F::FIRST),count=fields.get(object,F::COUNT),rank=fields.get(object,F::RANK),job=fields.get(object,F::JOB);
        I start,n,r,end;
        if(!integer(first.p,start)||!integer(count.p,n)||!integer(rank.p,r)||start<previous||n<=0||r<0||
           !PyUnicode_Check(job.p)||!add(start,n,end)) {
            if(PyErr_Occurred())throw Error();Py_RETURN_NOTIMPLEMENTED;
        }
        Ref status=fields.get(object,F::STATUS);
        bool paid=PyUnicode_CompareWithASCIIString(status.p,"Clansman")==0&&
            PyUnicode_CompareWithASCIIString(job.p,"Child")!=0&&PyUnicode_CompareWithASCIIString(job.p,"Retired")!=0;
        geometry->cohorts.push_back({start,end,r,Py_NewRef(job.p),paid});previous=end;
    }
    Ref capsule(PyCapsule_New(geometry.get(),capsule_name,destroy));
    if(!capsule.p)throw Error();geometry.release();return capsule.take();
}
static PyObject* active(PyObject* args) {
    PyObject *capsule,*primary;
    if(!PyArg_ParseTuple(args,"OO",&capsule,&primary))return nullptr;
    if(!PyCapsule_IsValid(capsule,capsule_name))Py_RETURN_NOTIMPLEMENTED;
    auto* geometry=static_cast<Geometry*>(PyCapsule_GetPointer(capsule,capsule_name));
    Ref rows(PySequence_Fast(primary,"Primary Gu ranges must be a sequence"));
    if(!rows.p)throw Error();
    Ref first_key(PyUnicode_InternFromString("first")),count_key(PyUnicode_InternFromString("count")),
        rank_key(PyUnicode_InternFromString("rank")),dead_key(PyUnicode_InternFromString("dead")),
        missed_key(PyUnicode_InternFromString("missed_since"));
    std::array<Ref,4> jobs{Ref(PyDict_New()),Ref(PyDict_New()),Ref(PyDict_New()),Ref(PyDict_New())};
    size_t ci=0;
    I previous_first=-1;
    for(Py_ssize_t i=0;i<PySequence_Fast_GET_SIZE(rows.p);++i) {
        roster_kernel::Band band;
        if(!roster_kernel::load_band(PySequence_Fast_GET_ITEM(rows.p,i),first_key.p,count_key.p,
               rank_key.p,dead_key.p,missed_key.p,band)||band.rank>3) {
            if(PyErr_Occurred())throw Error();Py_RETURN_NOTIMPLEMENTED;
        }
        if(band.first<previous_first)Py_RETURN_NOTIMPLEMENTED;
        previous_first=band.first;
        if(!band.ready)continue;
        while(ci<geometry->cohorts.size()&&geometry->cohorts[ci].end<=band.first)++ci;
        for(size_t j=ci;j<geometry->cohorts.size()&&geometry->cohorts[j].first<band.end;++j) {
            const Cohort& cohort=geometry->cohorts[j];
            if(cohort.rank<band.rank)continue;
            I count=std::max<I>(0,std::min(band.end,cohort.end)-std::max(band.first,cohort.first));
            Ref amount=number(count);
            for(I minimum=0;minimum<=band.rank;++minimum)add_counter(jobs[minimum].p,cohort.job,amount.p);
        }
    }
    return PyTuple_Pack(4,jobs[0].p,jobs[1].p,jobs[2].p,jobs[3].p);
}
static PyObject* payroll(PyObject* args){
    PyObject *capsule,*primary;
    if(!PyArg_ParseTuple(args,"OO",&capsule,&primary))return nullptr;
    if(!PyCapsule_IsValid(capsule,capsule_name))Py_RETURN_NOTIMPLEMENTED;
    auto* geometry=static_cast<Geometry*>(PyCapsule_GetPointer(capsule,capsule_name));
    Ref result(PyDict_New());
    auto append=[&](const Cohort& c,I count){if(count<=0||!c.paid)return;
        Ref rank=number(c.rank),key(PyTuple_Pack(2,rank.p,c.job)),amount=number(count);
        add_counter(result.p,key.p,amount.p);};
    for(const auto& c:geometry->cohorts)if(c.rank==0)append(c,c.end-c.first);
    Ref rows(PySequence_Fast(primary,"Primary ownership ranges must be a sequence"));if(!rows.p)throw Error();
    Ref first(PyUnicode_InternFromString("first")),count(PyUnicode_InternFromString("count")),
        rank(PyUnicode_InternFromString("rank")),dead(PyUnicode_InternFromString("dead")),missed(PyUnicode_InternFromString("missed_since"));
    size_t ci=0;
    for(Py_ssize_t i=0;i<PySequence_Fast_GET_SIZE(rows.p);++i){
        roster_kernel::Band b;if(!roster_kernel::load_band(PySequence_Fast_GET_ITEM(rows.p,i),first.p,count.p,rank.p,dead.p,missed.p,b)){
            if(PyErr_Occurred())throw Error();Py_RETURN_NOTIMPLEMENTED;}
        if(!b.ready)continue;
        while(ci<geometry->cohorts.size()&&geometry->cohorts[ci].end<=b.first)++ci;
        for(size_t j=ci;j<geometry->cohorts.size()&&geometry->cohorts[j].first<b.end;++j){const auto& c=geometry->cohorts[j];
            if(c.rank)append(c,std::max<I>(0,std::min(c.end,b.end)-std::max(c.first,b.first)));}
    }
    return result.take();
}
}
static PyObject* py_payroll_jobs(PyObject*,PyObject* args){
    try{return workforce_kernel::payroll(args);}
    catch(const market_flow::Error&){return nullptr;}
    catch(const std::bad_alloc&){return PyErr_NoMemory();}
}
static PyObject* py_pack_workforce_cohorts(PyObject*,PyObject* args) {
    try{return workforce_kernel::pack(args);}
    catch(const market_flow::Error&){return nullptr;}
    catch(const std::bad_alloc&){return PyErr_NoMemory();}
}
static PyObject* py_active_jobs(PyObject*,PyObject* args) {
    try{return workforce_kernel::active(args);}
    catch(const market_flow::Error&){return nullptr;}
    catch(const std::bad_alloc&){return PyErr_NoMemory();}
}
