// Maintained numeric labor contributions for an exclusive settlement owner.
// Geometry is rebuilt only when cohorts, meal groups or assigned resident IDs
// change. Meals still resolve daily; primary hunger can update this numeric
// workforce without a Python commit/re-capture between consecutive quiet days.
#pragma once
namespace span_labor {
using namespace economy_packet;
struct Weight {I farmers=0,artisans=0,keepers[3]{},units=0,workers=0;};
struct Totals {I harvest,output,keepers[3]{},units,workers;};
struct Plan {
    std::vector<Weight> weights;
    I base_farmers=0,base_producers=0,base_units=0,base_workers=0;
    Totals totals(const std::vector<Schedule>& schedules,I farmland)const {
        I farmers=base_farmers,producers=base_producers,units=base_units,workers=base_workers;
        Totals out{};
        need(weights.size()==schedules.size());
        for(size_t i=0;i<weights.size();++i)if(!schedules[i].dead_after&&!schedules[i].hungry_after){
            const auto& w=weights[i];farmers=sum(farmers,w.farmers);producers=sum(producers,w.artisans);
            units=sum(units,w.units);workers=sum(workers,w.workers);
            for(int r=0;r<3;++r)out.keepers[r]=sum(out.keepers[r],w.keepers[r]);
        }
        out.harvest=std::min(farmland,product(farmers,4));out.output=product(producers,10);
        out.units=units;out.workers=workers;return out;
    }
};
static constexpr const char* capsule_name="cultivation.span.labor.v1";
static void destroy(PyObject* capsule){
    auto* plan=static_cast<Plan*>(PyCapsule_GetPointer(capsule,capsule_name));if(plan)delete plan;
}
static bool eq(PyObject* text,const char* value){return PyUnicode_Check(text)&&PyUnicode_CompareWithASCIIString(text,value)==0;}
struct Rates {
    PyObject* function;
    std::unordered_map<PyObject*,std::array<I,10>> values;
    explicit Rates(PyObject* value):function(value){}
    I get(const workforce_kernel::Cohort& c){
        if(!c.paid)return 0;need(c.rank>=0&&c.rank<=9);
        auto found=values.find(c.job);
        if(found==values.end()){std::array<I,10> empty;empty.fill(-1);found=values.emplace(c.job,empty).first;}
        I& result=found->second[static_cast<size_t>(c.rank)];
        if(result<0){Ref rank=number(c.rank),value=call(function,{rank.p,c.job});result=nonnegative(read_int(value.p));}
        return result;
    }
};
static I free_count(I first,I end,const std::vector<I>& assigned){
    auto left=std::lower_bound(assigned.begin(),assigned.end(),first),right=std::lower_bound(left,assigned.end(),end);
    return end-first-static_cast<I>(right-left);
}
static bool standard_payroll(Packet& p){
    if(!ordinary_methods(p.market,"TribeMarket",{"_accrue_payroll"}))return false;
    PyObject* module=PyDict_GetItemString(PyImport_GetModuleDict(),"payroll");if(!module)return false;
    PyObject* names=PyModule_GetDict(module),*expected=PyDict_GetItemString(names,"_NATIVE_LABOR_METHODS");
    if(!expected||!PyTuple_Check(expected)||PyTuple_GET_SIZE(expected)!=3)return false;
    const char* fields[]={"rate","workforce","accrue"};
    for(int i=0;i<3;++i)if(PyDict_GetItemString(names,fields[i])!=PyTuple_GET_ITEM(expected,i))return false;
    return ordinary_methods(p.gu.p,"ResidentGu",{"ready"});
}
static Ref load(Packet& p,PyObject* grouped){
    if(!grouped||grouped==Py_None||!p.contracted||!standard_payroll(p))return hold(Py_None);
    Ref payroll=attr(p.market,"payroll");
    if(payroll.p==Py_None||integer_item(payroll.p,"last_accrual")!=p.gu_day)return hold(Py_None);
    Ref cache=attr(p.population,"_economic_workforce_cache");
    need(PyTuple_Check(cache.p)&&PyTuple_GET_SIZE(cache.p)==2&&PyTuple_GET_ITEM(cache.p,1)==grouped);
    PyObject* stamp=PyTuple_GET_ITEM(cache.p,0);need(PyTuple_Check(stamp)&&PyTuple_GET_SIZE(stamp)==4);
    PyObject* assigned=PyTuple_GET_ITEM(stamp,3);need(PyFrozenSet_Check(assigned));
    Ref packed=attr(p.population,"_native_workforce_cohorts"),schedules=attr(p.gu.p,"_schedules");
    PyObject* module=PyDict_GetItemString(PyImport_GetModuleDict(),"payroll");need(module!=nullptr);
    Ref rate=attr(module,"rate");Rates rates(rate.p);
    need(PyTuple_Check(packed.p)&&PyTuple_GET_SIZE(packed.p)==2);
    if(!compare(PyTuple_GET_ITEM(packed.p,0),attr(p.population,"revision").p,Py_EQ))return hold(Py_None);
    PyObject* geometry=PyTuple_GET_ITEM(packed.p,1);need(PyCapsule_IsValid(geometry,workforce_kernel::capsule_name));
    PyObject* prior=PyObject_GetAttrString(p.market,"_native_span_labor");
    if(!prior&&!PyErr_ExceptionMatches(PyExc_AttributeError))throw Error();if(!prior)PyErr_Clear();Ref old(prior);
    if(old.p&&PyTuple_Check(old.p)&&PyTuple_GET_SIZE(old.p)==5&&PyTuple_GET_ITEM(old.p,0)==geometry&&
       PyTuple_GET_ITEM(old.p,1)==schedules.p&&compare(PyTuple_GET_ITEM(old.p,2),assigned,Py_EQ)&&PyTuple_GET_ITEM(old.p,3)==rate.p){
        PyObject* result=PyTuple_GET_ITEM(old.p,4);need(PyCapsule_IsValid(result,capsule_name));return hold(result);
    }
    std::vector<I> reserved;Ref iterator(PyObject_GetIter(assigned));if(!iterator.p)throw Error();
    while(PyObject* next=PyIter_Next(iterator.p)){Ref serial(next);reserved.push_back(nonnegative(read_int(next)));}
    if(PyErr_Occurred())throw Error();std::sort(reserved.begin(),reserved.end());
    auto plan=std::make_unique<Plan>();plan->weights.resize(p.schedules.size());
    std::unordered_map<PyObject*,size_t> indexes,plain;
    for(size_t i=0;i<p.schedules.size();++i){
        indexes.emplace(p.schedules[i].object.p,i);Ref rows=attr(p.schedules[i].object.p,"plain");need(PyList_Check(rows.p));
        for(Py_ssize_t j=0;j<PyList_GET_SIZE(rows.p);++j)plain.emplace(PyList_GET_ITEM(rows.p,j),i);
    }
    auto* cohorts=static_cast<workforce_kernel::Geometry*>(PyCapsule_GetPointer(geometry,workforce_kernel::capsule_name));
    for(const auto& c:cohorts->cohorts){
        I count=free_count(c.first,c.end,reserved);
        if(eq(c.job,"Farmer")||eq(c.job,"Gu farmer"))plan->base_farmers=sum(plan->base_farmers,count);
        if(eq(c.job,"Artisan")||eq(c.job,"Laborer")||eq(c.job,"Gu artisan"))plan->base_producers=sum(plan->base_producers,count);
        if(c.rank==0&&c.paid){plan->base_units=sum(plan->base_units,product(count,rates.get(c)));plan->base_workers=sum(plan->base_workers,count);}
    }
    Ref primary=attr(p.gu.p,"primary");need(PyList_Check(primary.p));size_t ci=0;
    for(Py_ssize_t i=0;i<PyList_GET_SIZE(primary.p);++i){
        PyObject* band=PyList_GET_ITEM(primary.p,i);need(roster_kernel::ordinary_band(band));
        I first=nonnegative(integer_item(band,"first")),end=sum(first,nonnegative(integer_item(band,"count"))),rank=nonnegative(integer_item(band,"rank"));
        size_t index;
        if(!std::strcmp(Py_TYPE(band)->tp_name,"_Band")){
            Ref clock=attr(band,"_clock");auto found=indexes.find(clock.p);need(found!=indexes.end());index=found->second;
        }else{auto found=plain.find(band);need(found!=plain.end());index=found->second;}
        auto& w=plan->weights[index];
        while(ci<cohorts->cohorts.size()&&cohorts->cohorts[ci].end<=first)++ci;
        for(size_t j=ci;j<cohorts->cohorts.size()&&cohorts->cohorts[j].first<end;++j){
            const auto& c=cohorts->cohorts[j];if(!c.rank)continue;
            // Edited over-ranked equipment has historical payroll semantics
            // distinct from productive readiness; retain the reference path.
            need(c.rank>=rank);
            I left=std::max(first,c.first),right=std::min(end,c.end);if(left>=right)continue;
            I count=free_count(left,right,reserved);
            if(eq(c.job,"Gu farmer"))w.farmers=sum(w.farmers,count);
            if(eq(c.job,"Gu artisan"))w.artisans=sum(w.artisans,count);
            if(eq(c.job,"Resource keeper"))for(int r=0;r<3;++r)if(rank>=r+1)w.keepers[r]=sum(w.keepers[r],count);
            if(c.paid){w.units=sum(w.units,product(count,rates.get(c)));w.workers=sum(w.workers,count);}
        }
    }
    Ref result(PyCapsule_New(plan.get(),capsule_name,destroy));if(!result.p)throw Error();plan.release();
    Ref saved(PyTuple_Pack(5,geometry,schedules.p,assigned,rate.p,result.p));set(p.market,"_native_span_labor",saved.p);
    return result;
}
}
