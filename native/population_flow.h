// One ordinary regional day, including food, production and household ledgers.
// Year boundaries and custom extension models remain on the public Python path.
#include "economy_packet.h"
namespace population_flow {
using namespace market_flow;

static Ref get_count(PyObject* values, const char* name) {
    PyObject* found=PyDict_GetItemString(values,name);
    return found?hold(found):number(0);
}
static Ref combine(PyObject* a, PyObject* b, PyObject* c, PyObject* d) {
    Ref first=plus(a,b), second=plus(c,d);
    return plus(first.p,second.p);
}

struct WorkforceScope {
    PyObject* population;
    bool armed=false;
    explicit WorkforceScope(PyObject* pop): population(pop) {}
    void open() {
        PyObject* old=PyObject_GetAttrString(population,"_workforce_epoch");
        if (!old && !PyErr_ExceptionMatches(PyExc_AttributeError)) throw Error();
        if (!old) PyErr_Clear();
        Ref prior=old?Ref(old):number(0), one=number(1), next=plus(prior.p,one.p);
        set(population,"_workforce_epoch",next.p);
        Ref cache(PyDict_New());
        set(population,"_working_context_cache",cache.p);
        set(population,"_workforce_scope",Py_True);
        armed=true;
    }
    void close() {
        if (!armed) return;
        armed=false;
        set(population,"_workforce_scope",Py_False);
        Ref cache(PyDict_New());
        set(population,"_working_context_cache",cache.p);
    }
    ~WorkforceScope() {
        if (!armed) return;
        PyObject *type=nullptr,*value=nullptr,*traceback=nullptr;
        PyErr_Fetch(&type,&value,&traceback);
        PyObject_SetAttrString(population,"_workforce_scope",Py_False);
        PyObject* cache=PyDict_New();
        if (cache) { PyObject_SetAttrString(population,"_working_context_cache",cache); Py_DECREF(cache); }
        if (PyErr_Occurred()) PyErr_Clear();
        PyErr_Restore(type,value,traceback);
    }
};

// The economic transaction reads these private copies without exposing them to
// Python callers. Public working_jobs() retains Counter copies and extension
// callbacks still run for every distinct workforce query, in the same order.
static Ref working_inputs(PyObject* pop,PyObject* method,PyObject* target,I minimum_rank,bool fed,bool standard) {
    Ref ranking=number(minimum_rank);
    if(!standard){
        if(!minimum_rank&&!fed)return call(method,{target});
        return call(method,{target,ranking.p,fed?Py_True:Py_False});
    }
    Ref sync=attr(pop,"_sync_demographics");call(sync.p,{});
    Ref gu=attr(pop,"gu");
    Ref source;
    if(fed&&gu.p!=Py_None) {
        Ref reconcile=attr(gu.p,"reconcile");call(reconcile.p,{});
        Ref cache=attr(gu.p,"_active_cache");
        PyObject* known=PyDict_GetItemWithError(cache.p,ranking.p);
        if(!known&&PyErr_Occurred())throw Error();
        if(known)source=hold(known);
        else{Ref active=attr(gu.p,"active_jobs");source=call(active.p,{ranking.p});}
    }else{
        Ref counters=attr(pop,"_rank_jobs");
        PyObject* known=PyDict_GetItemWithError(counters.p,ranking.p);
        if(!known&&PyErr_Occurred())throw Error();
        source=known?hold(known):Ref(PyDict_New());
    }
    if(!PyDict_Check(source.p))return call(method,{target,ranking.p,fed?Py_True:Py_False});
    Ref jobs(PyDict_Copy(source.p));
    PyObject* callback_object=PyObject_GetAttrString(pop,"assigned_workers");
    if(!callback_object){if(!PyErr_ExceptionMatches(PyExc_AttributeError))throw Error();PyErr_Clear();return jobs;}
    Ref callback(callback_object);
    int enabled=PyObject_IsTrue(callback.p);if(enabled<0)throw Error();
    if(!enabled)return jobs;
    Ref reserved=call(callback.p,{target,ranking.p,fed?Py_True:Py_False});
    Ref entries(PyMapping_Items(reserved.p)),zero=number(0);
    if(!entries.p)throw Error();
    for(Py_ssize_t i=0;i<PyList_GET_SIZE(entries.p);++i){
        PyObject* pair=PyList_GET_ITEM(entries.p,i),*key=PyTuple_GET_ITEM(pair,0),*count=PyTuple_GET_ITEM(pair,1);
        PyObject* before=PyDict_GetItemWithError(jobs.p,key);if(!before&&PyErr_Occurred())throw Error();
        Ref after=minus(before?before:zero.p,count);
        put_index(jobs.p,key,compare(after.p,zero.p,Py_LT)?zero.p:after.p);
    }
    return jobs;
}

static Ref economic_inputs(PyObject* pop, PyObject* target,Ref& keeper_counts,Ref* groups_out=nullptr) {
    Ref jobs_method=attr(pop,"working_jobs"),one=number(1),gu=attr(pop,"gu");
    bool standard=economy_packet::ordinary_methods(pop,"VillagePopulation",{"working_jobs"})&&
        (gu.p==Py_None||economy_packet::ordinary_methods(gu.p,"ResidentGu",{"active_jobs","reconcile"}));
    Ref grouped;
    if(standard){
        PyObject* callback=PyObject_GetAttrString(pop,"_economic_workforce");
        if(callback){Ref method(callback);grouped=call(method.p,{target});}
        else if(PyErr_ExceptionMatches(PyExc_AttributeError))PyErr_Clear();
        else throw Error();
    }
    bool cached=grouped.p&&grouped.p!=Py_None&&PyTuple_Check(grouped.p)&&PyTuple_GET_SIZE(grouped.p)==4;
    if(groups_out)*groups_out=cached?hold(grouped.p):hold(Py_None);
    Ref farmland=attr(pop,"farmland"),food=attr(pop,"food"),total=attr(pop,"total");
    if(cached){
        PyObject* previous=PyObject_GetAttrString(pop,"_native_economic_inputs");
        if(!previous&&!PyErr_ExceptionMatches(PyExc_AttributeError))throw Error();
        if(!previous)PyErr_Clear();
        Ref saved(previous);
        if(saved.p&&PyTuple_Check(saved.p)&&PyTuple_GET_SIZE(saved.p)==6&&
           PyTuple_GET_ITEM(saved.p,0)==grouped.p&&PyTuple_GET_ITEM(saved.p,1)==farmland.p&&
           PyTuple_GET_ITEM(saved.p,2)==total.p){
            keeper_counts=hold(PyTuple_GET_ITEM(saved.p,3));
            PyObject* fed=PyTuple_GET_ITEM(saved.p,4),*unfed=PyTuple_GET_ITEM(saved.p,5);
            Ref harvest=item(fed,"harvest"),available=plus(harvest.p,food.p);
            Ref result(PyDict_Copy(compare(available.p,total.p,Py_GE)?fed:unfed));
            put(result.p,"food",food.p);return result;
        }
    }
    Ref working=cached?hold(PyTuple_GET_ITEM(grouped.p,0)):working_inputs(pop,jobs_method.p,target,0,false,standard);
    Ref active=cached?hold(PyTuple_GET_ITEM(grouped.p,1)):working_inputs(pop,jobs_method.p,target,1,true,standard);
    Ref second=cached?hold(PyTuple_GET_ITEM(grouped.p,2)):working_inputs(pop,jobs_method.p,target,2,true,standard);
    Ref third=cached?hold(PyTuple_GET_ITEM(grouped.p,3)):working_inputs(pop,jobs_method.p,target,3,true,standard);
    Ref keeper_one=get_count(active.p,"Resource keeper"),keeper_two=get_count(second.p,"Resource keeper"),
        keeper_three=get_count(third.p,"Resource keeper");
    keeper_counts=Ref(PyTuple_Pack(3,keeper_one.p,keeper_two.p,keeper_three.p));
    Ref farmers=get_count(working.p,"Farmer"), gu_farmers=get_count(working.p,"Gu farmer");
    Ref fed_farmers=get_count(active.p,"Gu farmer"), zero=number(0), four=number(4), ten=number(10);
    Ref all_farmers=combine(farmers.p,gu_farmers.p,fed_farmers.p,zero.p);
    Ref possible_harvest=times(all_farmers.p,four.p);
    Ref harvest=minimum(farmland.p,possible_harvest.p),subsistence=plus(harvest.p,food.p);
    Ref artisans=get_count(working.p,"Artisan"), laborers=get_count(working.p,"Laborer");
    Ref gu_artisans=get_count(working.p,"Gu artisan"), active_artisans=get_count(active.p,"Gu artisan");
    Ref producers=combine(artisans.p,laborers.p,gu_artisans.p,active_artisans.p),output=times(producers.p,ten.p);
    if(compare(output.p,zero.p,Py_LT))output=hold(zero.p);
    Ref production=hold(compare(subsistence.p,total.p,Py_GE)?output.p:zero.p);
    Ref jobs=attr(pop,"_demographic_jobs"), ranks=attr(pop,"_demographic_ranks");
    Ref result(PyDict_New());
    put(result.p,"total",total.p); put(result.p,"jobs",jobs.p); put(result.p,"ranks",ranks.p);
    put(result.p,"normal_output",production.p); put(result.p,"food",food.p);
    put(result.p,"harvest",harvest.p); put(result.p,"consumption",total.p);
    if(cached){
        Ref fed(PyDict_Copy(result.p)),unfed(PyDict_Copy(result.p));
        put(fed.p,"normal_output",output.p);put(unfed.p,"normal_output",zero.p);
        Ref snapshot(PyTuple_Pack(6,grouped.p,farmland.p,total.p,keeper_counts.p,fed.p,unfed.p));
        set(pop,"_native_economic_inputs",snapshot.p);
    }
    return result;
}

static PyObject* advance(PyObject* args) {
    PyObject *market,*now;
    int packet_enabled=1;
    if (!PyArg_ParseTuple(args,"OO|p",&market,&now,&packet_enabled)) return nullptr;
    Ref seconds_per_day=number(86400), day_quotient=floor_divide(now,seconds_per_day.p);
    Ref target(PyNumber_Long(day_quotient.p));
    Ref imports_value;
    PyObject* imports=PyObject_GetAttrString(market,"imports_caravan_only");
    if (!imports) {
        if (PyErr_ExceptionMatches(PyExc_AttributeError)) { PyErr_Clear(); Py_RETURN_NOTIMPLEMENTED; }
        throw Error();
    }
    imports_value=Ref(imports);
    if (PyObject_IsTrue(imports_value.p)!=1) { Py_RETURN_NOTIMPLEMENTED; }
    Ref pop=attr(market,"population");
    if (pop.p==Py_None) { Py_RETURN_NOTIMPLEMENTED; }
    // An extension may change results between calls to the same rank. The
    // public sequence, including its call count, remains authoritative there.
    if(!economy_packet::ordinary_methods(pop.p,"VillagePopulation",{"working_jobs"})){
        Py_RETURN_NOTIMPLEMENTED;
    }
    Ref current=attr(pop.p,"day");
    I day_i,current_i;
    if (!integer(target.p,day_i) || !integer(current.p,current_i) || current_i==HIGH ||
        day_i!=current_i+1 || day_i%360==0) {
        if (PyErr_Occurred()) throw Error();
        Py_RETURN_NOTIMPLEMENTED;
    }
    Ref sync=attr(pop.p,"_sync_demographics");
    call(sync.p,{});
    Ref total=attr(pop.p,"total");
    int populated=PyObject_IsTrue(total.p);
    if (populated<0) throw Error();
    if (!populated) { Py_RETURN_NOTIMPLEMENTED; }
    WorkforceScope scope(pop.p);
    scope.open();
    Ref keepers;
    Ref residents=economic_inputs(pop.p,target.p,keepers);
    Ref packed(packet_enabled?economy_packet::run(market,pop.p,residents.p,day_i,keepers.p):hold(Py_NotImplemented).take());
    if (!packed.p) throw Error();
    if (packed.p!=Py_NotImplemented) {
        scope.close();
        return packed.take();
    }
    Ref zero=number(0), one=number(1), ninety=number(90);
    Ref food=attr(pop.p,"food"), old_unfed=attr(pop.p,"unfed"), old_carry=attr(pop.p,"food_export_carry");
    Ref harvest=item(residents.p,"harvest"), delta=minus(harvest.p,total.p);
    Ref balance=plus(food.p,delta.p), capacity=times(total.p,ninety.p);
    Ref negative_balance(PyNumber_Negative(balance.p));
    Ref deficit=hold(compare(negative_balance.p,zero.p,Py_GT)?negative_balance.p:zero.p);
    Ref unfed=plus(old_unfed.p,deficit.p), excess=minus(balance.p,capacity.p);
    Ref surplus=hold(compare(excess.p,zero.p,Py_GT)?excess.p:zero.p);
    Ref clipped=minimum(capacity.p,balance.p);
    if (compare(clipped.p,zero.p,Py_LT)) clipped=number(0);
    Ref exports=plus(surplus.p,old_carry.p);
    set(pop.p,"unfed",unfed.p); set(pop.p,"food",clipped.p); set(pop.p,"food_export_carry",zero.p);
    Ref callback_args(PyTuple_Pack(5,market,one.p,residents.p,exports.p,keepers.p));
    Ref applied(market_flow::apply(callback_args.p));
    if (!applied.p) throw Error();
    if (applied.p==Py_NotImplemented) {
        // The market kernel guarantees Unsupported precedes its own mutations.
        // Restore the food phase before the public implementation takes over.
        set(pop.p,"unfed",old_unfed.p); set(pop.p,"food",food.p); set(pop.p,"food_export_carry",old_carry.p);
        scope.close();
        Py_RETURN_NOTIMPLEMENTED;
    }
    scope.close();
    set(pop.p,"day",target.p); set(market,"last_day",target.p);
    Ref gu=attr(market,"resident_gu"), gu_day=attr(gu.p,"day");
    if (compare(gu_day.p,target.p,Py_LT)) {
        Ref feed=attr(gu.p,"advance_day");
        call(feed.p,{target.p});
    }
    Py_RETURN_NONE;
}
} // namespace population_flow

static PyObject* py_market_advance(PyObject*, PyObject* args) {
    try { return population_flow::advance(args); }
    catch (const market_flow::Error&) { return nullptr; }
    catch (const std::bad_alloc&) { return PyErr_NoMemory(); }
}
