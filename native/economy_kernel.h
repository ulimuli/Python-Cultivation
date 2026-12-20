// Ordered village production and household settlement. Python owns the public
// ledgers; this boundary visits compact settlement inputs, never resident rows.
// Gu feeding is an explicit callback between wage and household settlement.
#include <initializer_list>
#include <new>
#include <string_view>
#include <unordered_map>

namespace market_flow {
struct Error {};
// These bounded numeric loops perform no I/O, acquire no locks and call no
// Python API. Free-threaded workers already execute them concurrently; a
// detach/reattach pair on every small packet only adds runtime coordination.
// Ordinary builds still release the GIL during the pure calculation.
struct NumericSection {
#ifndef Py_GIL_DISABLED
    PyThreadState* saved=PyEval_SaveThread();
    ~NumericSection(){PyEval_RestoreThread(saved);}
#endif
};
struct Ref {
    PyObject* p;
    explicit Ref(PyObject* value=nullptr): p(value) { if (!p && PyErr_Occurred()) throw Error(); }
    ~Ref() { Py_XDECREF(p); }
    Ref(const Ref&) = delete;
    Ref& operator=(const Ref&) = delete;
    Ref(Ref&& other) noexcept: p(other.p) { other.p=nullptr; }
    Ref& operator=(Ref&& other) noexcept { Py_XDECREF(p); p=other.p; other.p=nullptr; return *this; }
    PyObject* take() { PyObject* value=p; p=nullptr; return value; }
};
static Ref field(const char* name){
    // Immutable, eagerly initialized interned keys avoid millions of transient
    // Unicode allocations in packet capture/commit and cross-core refcounts.
    static const std::unordered_map<std::string_view,PyObject*> fields=[] {
        std::unordered_map<std::string_view,PyObject*> result;
        for(const char* key:{
            "1","2","Cohort","_Band","_Schedule","__dict__","__wrapped__","_accrue_payroll","_active_cache",
            "_annual_cohorts","_compact","_feed_all","_material","_purchase","_starve_all",
            "_active_population_revision","_append","_availability_signature","_clock","_demand_cache","_demand_profiles",
            "_demographic_jobs","_demographic_ranks","_dynamic_quote_terms","_ensure_schedules","_fulfill_household_orders",
            "_gu_jobs","_household_market","_merge_pairs","_missing_cache","_native_partial_cache","_native_roster_cohorts",
            "_owner","_rank_jobs","_resident_slots","_schedule_dirty","_schedule_template_stamp","_schedules",
            "_settled_clocks","_shared_clocks","_sync_demographics","_workers","_workforce_epoch","_workforce_scope",
            "_working_context_cache","_write_plain_clock","academy","active_jobs","advance_day","amount",
            "availability_revision","bands","births","bonus_escrow","born","capacity","cargo","cargo_clock",
            "category","city","clan","clan_name","cohorts","coins","consumed","consumption","cooldowns","coord",
            "count","day","dead","deadline","demand","duration","expected_household_cost","farmland","feeding",
            "feeding_clock","feeding_due","first","food","food_export_carry","food_target","game","goods",
            "grace_hours","gu","gu_cargo","gu_hunger","gu_progress","hall","harvest","history","hours",
            "household_demand","household_next_trade","household_orders","household_pantry","household_stones","household_quote",
            "hungry_since","id","interval_hours","issuer","item","job","jobs","kind","last_day",
            "local_mission_version","lost","market","markets","material","material_name","materials","member",
            "merit","missed_since","monthly_prices","mortality","name","network","next_emergence","next_feed",
            "next_provision","normal_output","now","npc_team","offers","original","pantry","path","payroll",
            "people","plain","population","price","price_target","primary","primeval_stones","product","production",
            "production_periods","production_progress","promotion_carry","purchase_for_households","quantity","rank",
            "ranks","rarity","reason","reconcile","record_result","resident_gu","resource","return_at","revision",
            "reward","role","route","routes","secured_day","security","security_gain","shipments","slot",
            "specialty","stage","start_at","starts","state","state_revision","status","stock","summary","tasks","teams",
            "template","templates","title","total","unfed","unmet","value","villages","wild","working_jobs"}){
            PyObject* value=PyUnicode_InternFromString(key);if(!value)throw Error();result.emplace(key,value);
        }
        return result;
    }();
    auto found=fields.find(name);
    return Ref(found==fields.end()?PyUnicode_FromString(name):Py_NewRef(found->second));
}
static Ref hold(PyObject* value) { Py_XINCREF(value); return Ref(value); }
// Known ownership dictionaries deliberately expose current meal clocks through
// Python mapping callbacks. Structural copies read the underlying static cells
// here; their callers explicitly materialize the three shared clock values.
static Ref raw_dict_copy(PyObject* source){
    Ref result(PyDict_New());PyObject *key,*value;Py_ssize_t at=0;
    while(PyDict_Next(source,&at,&key,&value))if(PyDict_SetItem(result.p,key,value)<0)throw Error();
    return result;
}
static Ref attr(PyObject* value, const char* key) {
    Ref name=field(key),out(PyObject_GetAttr(value,name.p));
    if (!out.p) throw Error();
    return out;
}
static Ref item(PyObject* dict, const char* key) {
    if (!PyDict_Check(dict)) { PyErr_SetString(PyExc_TypeError,"Expected a village ledger dictionary"); throw Error(); }
    Ref name=field(key);PyObject* value=PyDict_GetItemWithError(dict,name.p);
    if (!value) { if (!PyErr_Occurred()) PyErr_SetString(PyExc_KeyError,key); throw Error(); }
    return hold(value);
}
static Ref indexed(PyObject* dict, PyObject* key) {
    PyObject* value=PyObject_GetItem(dict,key);
    if (!value) throw Error();
    return Ref(value);
}
static void set(PyObject* obj, const char* key, PyObject* value) {
    Ref name=field(key);if (PyObject_SetAttr(obj,name.p,value)<0) throw Error();
}
static void put(PyObject* obj, const char* key, PyObject* value) {
    Ref name=field(key);if (PyDict_SetItem(obj,name.p,value)<0) throw Error();
}
static void put_index(PyObject* obj, PyObject* key, PyObject* value) {
    if (PyObject_SetItem(obj,key,value)<0) throw Error();
}
static bool compare(PyObject* a, PyObject* b, int op) {
    int result=PyObject_RichCompareBool(a,b,op);
    if (result<0) throw Error();
    return result!=0;
}
static Ref minimum(PyObject* a, PyObject* b) { return hold(compare(b,a,Py_LT) ? b : a); }
static Ref plus(PyObject* a, PyObject* b) { return Ref(PyNumber_Add(a,b)); }
static Ref minus(PyObject* a, PyObject* b) { return Ref(PyNumber_Subtract(a,b)); }
static Ref times(PyObject* a, PyObject* b) { return Ref(PyNumber_Multiply(a,b)); }
static Ref divide(PyObject* a, PyObject* b) { return Ref(PyNumber_TrueDivide(a,b)); }
static Ref floor_divide(PyObject* a, PyObject* b) { return Ref(PyNumber_FloorDivide(a,b)); }
static Ref number(I value) { return Ref(PyLong_FromLongLong(value)); }
static Ref call(PyObject* method, std::initializer_list<PyObject*> args) {
    Ref out(PyObject_Vectorcall(method,args.begin(),args.size(),nullptr));
    if (!out.p) throw Error();
    return out;
}
static Ref rounded_money(PyObject* value) {
    Ref rounded(PyObject_CallMethod(value,"__round__","i",6));
    if (!rounded.p) throw Error();
    Ref whole(PyNumber_Long(rounded.p));
    if (!whole.p) throw Error();
    return compare(rounded.p,whole.p,Py_EQ) ? std::move(whole) : std::move(rounded);
}
static Ref wallet_budget(PyObject* wallet) {
    Ref million=number(1000000);
    Ref scaled=times(wallet,million.p);
    Ref rounded(PyObject_CallMethod(scaled.p,"__round__",nullptr));
    if (!rounded.p) throw Error();
    return Ref(PyNumber_Long(rounded.p));
}
static void add_counter(PyObject* counter, PyObject* key, PyObject* amount) {
    PyObject* before=PyDict_GetItemWithError(counter,key);
    if (!before && PyErr_Occurred()) throw Error();
    if (before) { Ref next=plus(before,amount); put_index(counter,key,next.p); }
    else put_index(counter,key,amount);
}
static void add_stock(PyObject* entry, PyObject* amount, PyObject* capacity) {
    Ref old=item(entry,"amount");
    Ref proposed=plus(old.p,amount);
    Ref clipped=minimum(capacity,proposed.p);
    put(entry,"amount",clipped.p);
}
static Ref expected_cost(PyObject* market, PyObject* curves, PyObject* legacy,
                         PyObject* entry, PyObject* name, PyObject* count) {
    Ref stock=item(entry,"amount");
    Ref multiplier(PyFloat_FromDouble(1.0));
    Ref terms=call(curves,{entry,Py_True,multiplier.p});
    I n,s; Terms t;
    if (!integer(count,n) || !integer(stock.p,s) || !terms_from(terms.p,t) || n<0 || s<0) {
        if (PyErr_Occurred()) throw Error();
        return call(legacy,{name,count});
    }
    I available=n<s?n:s, current_cost, empty_price;
    if (!quote(available,s,true,t,current_cost) || !quote(1,0,true,t,empty_price))
        return call(legacy,{name,count});
    Ref actual=number(current_cost), missing=number(n-available), million=number(1000000);
    // price() rounds to stones before expected_household_cost converts that
    // price back to microstones. Retain that floating-point boundary exactly.
    Ref unit_micros=number(empty_price>1?empty_price:1);
    Ref unit_stones=divide(unit_micros.p,million.p), price_stones=rounded_money(unit_stones.p);
    Ref unit=wallet_budget(price_stones.p), absent=times(missing.p,unit.p);
    Ref total=plus(actual.p,absent.p);
    Ref stones=divide(total.p,million.p);
    return rounded_money(stones.p);
}

// Return true if native settlement was applied, false only before any change.
static bool supported(PyObject* market, PyObject* days, PyObject* residents, PyObject* exports) {
    if (!PyDict_Check(residents) || !PyLong_Check(days) || !PyLong_Check(exports)) return false;
    PyObject* imports_value=PyObject_GetAttrString(market,"imports_caravan_only");
    if (!imports_value) { PyErr_Clear(); return false; }
    Ref imports(imports_value);
    int yes=PyObject_IsTrue(imports.p);
    if (yes<0) throw Error();
    return yes!=0;
}

static PyObject* apply(PyObject* args) {
    PyObject *market,*days,*residents,*exports,*keeper_input=Py_None;
    if (!PyArg_ParseTuple(args,"OOOO|O",&market,&days,&residents,&exports,&keeper_input)) return nullptr;
    if (!supported(market,days,residents,exports)) { Py_RETURN_NOTIMPLEMENTED; }
    Ref pop=attr(market,"population"), gu=attr(market,"resident_gu");
    if (pop.p==Py_None || gu.p==Py_None) { Py_RETURN_NOTIMPLEMENTED; }
    Ref pop_day=attr(pop.p,"day");
    Ref day=plus(pop_day.p,days);
    // All unsupported-input exits precede production, wallets or Gu changes.
    I day_i, days_i;
    if (!integer(day.p,day_i) || !integer(days,days_i) || days_i<1) {
        if (PyErr_Occurred()) throw Error();
        Py_RETURN_NOTIMPLEMENTED;
    }
    Ref goods=attr(market,"goods"), progress=attr(market,"production_progress");
    Ref gu_progress=attr(market,"gu_progress"), product=attr(market,"product");
    Ref capacity=attr(market,"capacity"), specialty=attr(market,"specialty");
    Ref rank=attr(market,"rank");
    Ref jobs=attr(pop.p,"working_jobs");
    Ref curves=attr(market,"_dynamic_quote_terms");
    Ref legacy_cost=attr(market,"expected_household_cost");
    Ref household_method=attr(market,"household_demand");
    Ref feeding_due=attr(gu.p,"feeding_due"), feed=attr(gu.p,"advance_day");
    Ref fallback_purchase=attr(market,"purchase_for_households");
    Ref household=call(household_method.p,{residents});
    if (!PyDict_Check(goods.p) || !PyDict_Check(household.p) || !PyDict_Check(progress.p) ||
        !PyDict_Check(gu_progress.p) || !PyDict_Check(product.p)) { Py_RETURN_NOTIMPLEMENTED; }
    Ref zero=number(0), twelve=number(12), fivehundred=number(500), one=number(1);
    PyObject* household_interval_value=PyObject_GetAttrString(market,"household_interval");
    if(!household_interval_value&&!PyErr_ExceptionMatches(PyExc_AttributeError))throw Error();
    if(!household_interval_value)PyErr_Clear();
    Ref household_interval(household_interval_value?household_interval_value:PyLong_FromLong(1));
    I household_interval_i;
    if(!integer(household_interval.p,household_interval_i)||household_interval_i<1){
        if(PyErr_Occurred())throw Error();Py_RETURN_NOTIMPLEMENTED;
    }
    Ref food(PyUnicode_FromString("Normal Common Food path materials"));
    Ref normal(PyUnicode_FromFormat("Normal Common %U materials",specialty.p));
    Ref normal_output=item(residents,"normal_output"), harvest=item(residents,"harvest");
    Ref household_food=item(residents,"food"), consumption=item(residents,"consumption");
    Ref ranks=item(residents,"ranks"), product_name=item(product.p,"item");
    Ref product_rarity=item(product.p,"rarity"), product_rank=item(product.p,"rank");
    Ref output=times(normal_output.p,days);
    Ref food_stock=indexed(goods.p,food.p), normal_stock=indexed(goods.p,normal.p);
    Ref population_food=plus(harvest.p,household_food.p);
    bool fed=compare(population_food.p,consumption.p,Py_GE);
    Ref keepers[3];
    bool passed_keepers=keeper_input!=Py_None;
    if (passed_keepers && (!PyTuple_Check(keeper_input) || PyTuple_GET_SIZE(keeper_input)!=3))
        { Py_RETURN_NOTIMPLEMENTED; }
    for (int r=1;r<=3;++r) {
        if (passed_keepers) keepers[r-1]=hold(PyTuple_GET_ITEM(keeper_input,r-1));
        else {
            Ref ranking=number(r);
            Ref workers=call(jobs.p,{day.p,ranking.p,Py_True});
            PyObject* count=PyDict_GetItemString(workers.p,"Resource keeper");
            keepers[r-1]=count?hold(count):number(0);
        }
        if (!PyLong_Check(keepers[r-1].p)) { Py_RETURN_NOTIMPLEMENTED; }
    }
    // Production and financial mutation begin here. Subsequent large integers
    // use Python arithmetic or the existing public transaction fallback.
    add_stock(food_stock.p,exports,capacity.p);
    if (!(compare(normal.p,food.p,Py_EQ) && !compare(output.p,exports,Py_EQ)))
        add_stock(normal_stock.p,output.p,capacity.p);
    for (int r=1;r<=3;++r) {
        if (!fed || !compare(keepers[r-1].p,zero.p,Py_GT)) continue;
        Ref name(PyUnicode_FromFormat("Rank %d Common %U materials",r,specialty.p));
        PyObject* existing=PyDict_GetItemWithError(goods.p,name.p);
        if (!existing && PyErr_Occurred()) throw Error();
        Ref entry;
        if (existing) entry=hold(existing);
        else {
            PyObject* economy=PyDict_GetItemString(PyImport_GetModuleDict(),"economy");
            if (!economy) { PyErr_SetString(PyExc_RuntimeError,"Missing economy module"); throw Error(); }
            Ref factory=attr(economy,"resource"), ranking=number(r);
            entry=call(factory.p,{specialty.p,ranking.p});
            put_index(goods.p,name.p,entry.p);
        }
        Ref output_per_day=times(keepers[r-1].p,twelve.p), amount=times(output_per_day.p,days);
        add_stock(entry.p,amount.p,capacity.p);
        add_counter(gu_progress.p,name.p,amount.p);
    }
    I rank_i;
    Ref special_keepers;
    if (integer(rank.p,rank_i) && rank_i>=1 && rank_i<=3) special_keepers=hold(keepers[rank_i-1].p);
    else {
        if (PyErr_Occurred()) throw Error();
        Ref workers=call(jobs.p,{day.p,rank.p,Py_True});
        PyObject* count=PyDict_GetItemString(workers.p,"Resource keeper");
        special_keepers=count?hold(count):number(0);
    }
    Ref productive=(fed && PyObject_IsTrue(special_keepers.p))?hold(days):number(0);
    PyObject* old_progress=PyDict_GetItemWithError(progress.p,product_name.p);
    if (!old_progress && PyErr_Occurred()) throw Error();
    Ref productive_sum=plus(productive.p,old_progress?old_progress:zero.p);
    Ref periods=attr(market,"production_periods"), period=indexed(periods.p,product_name.p);
    Ref quotient(PyNumber_Divmod(productive_sum.p,period.p));
    if (!quotient.p) throw Error();
    PyObject* cycles=PyTuple_GET_ITEM(quotient.p,0);
    put_index(progress.p,product_name.p,PyTuple_GET_ITEM(quotient.p,1));
    if (PyUnicode_CompareWithASCIIString(product_rarity.p,"Common")!=0) {
        Ref production=attr(market,"production"), units=indexed(production.p,product_name.p);
        Ref amount=times(cycles,units.p), stock=indexed(goods.p,product_name.p);
        add_stock(stock.p,amount.p,capacity.p);
        I product_rank_i;
        if (integer(product_rank.p,product_rank_i) && product_rank_i>=1 && product_rank_i<=3 && compare(amount.p,zero.p,Py_GT))
            add_counter(gu_progress.p,product_name.p,amount.p);
        else if (PyErr_Occurred()) throw Error();
    }
    if(household_interval_i>1){
        Ref payroll=attr(market,"payroll");
        if(payroll.p!=Py_None){Ref apply=attr(market,"_accrue_payroll");call(apply.p,{day.p,residents});}
        Ref next_trade=attr(market,"household_next_trade");
        if(compare(day.p,next_trade.p,Py_GE)){
            Ref settle=attr(market,"_household_market");call(settle.p,{day.p,residents});
        }
        call(attr(market,"_fulfill_household_orders").p,{});
        call(feed.p,{day.p});
        Py_RETURN_NONE;
    }
    Ref due=call(feeding_due.p,{day.p});
    Ref upkeep=number(0), equipment=number(0);
    PyObject *name,*count; Py_ssize_t position=0;
    while (PyDict_Next(due.p,&position,&name,&count)) {
        Ref entry=indexed(goods.p,name);
        Ref cost=expected_cost(market,curves.p,legacy_cost.p,entry.p,name,count);
        upkeep=plus(upkeep.p,cost.p);
    }
    position=0;
    while (PyDict_Next(household.p,&position,&name,&count)) {
        Ref entry=indexed(goods.p,name);
        Ref cost=expected_cost(market,curves.p,legacy_cost.p,entry.p,name,count);
        equipment=plus(equipment.p,cost.p);
    }
    Ref cultivators=number(0); position=0;
    while (PyDict_Next(ranks.p,&position,&name,&count)) {
        int nonzero=PyObject_IsTrue(name);
        if (nonzero<0) throw Error();
        if (nonzero) cultivators=plus(cultivators.p,count);
    }
    Ref levy_count=floor_divide(cultivators.p,fivehundred.p);
    Ref levy=hold(compare(levy_count.p,one.p,Py_GT)?levy_count.p:one.p);
    Ref expenses=plus(upkeep.p,equipment.p), wage_total=plus(expenses.p,levy.p);
    Ref wage=rounded_money(wage_total.p), coins=attr(market,"coins"), wallet=attr(pop.p,"household_stones");
    Ref paid=minimum(wage.p,coins.p), purse_after=minus(coins.p,paid.p);
    set(market,"coins",purse_after.p);
    Ref with_wage=plus(wallet.p,paid.p), rounded_wage=rounded_money(with_wage.p);
    set(pop.p,"household_stones",rounded_wage.p);
    call(feed.p,{day.p});

    position=0;
    while (PyDict_Next(household.p,&position,&name,&count)) {
        Ref entry=indexed(goods.p,name), stock=item(entry.p,"amount");
        Ref limit=minimum(count,stock.p);
        if (!compare(limit.p,zero.p,Py_GT)) continue;
        Ref current_wallet=attr(pop.p,"household_stones"), budget=wallet_budget(current_wallet.p);
        if (!compare(budget.p,zero.p,Py_GT)) continue;
        Ref multiplier(PyFloat_FromDouble(1.0));
        Ref terms=call(curves.p,{entry.p,Py_True,multiplier.p});
        I limit_i,stock_i,budget_i; Terms t;
        if (!integer(limit.p,limit_i) || !integer(stock.p,stock_i) || !integer(budget.p,budget_i) ||
            !terms_from(terms.p,t) || limit_i<0 || stock_i<0 || budget_i<0) {
            if (PyErr_Occurred()) throw Error();
            call(fallback_purchase.p,{name,count}); continue;
        }
        I low=0,high=limit_i,cost_i=0; bool ok=quote(high,stock_i,true,t,cost_i);
        if (ok && cost_i<=budget_i) low=high;
        while (ok && low<high) {
            I middle=low+(high-low)/2+(high-low)%2;
            ok=quote(middle,stock_i,true,t,cost_i);
            if (ok && cost_i<=budget_i) low=middle; else high=middle-1;
        }
        if (ok) ok=quote(low,stock_i,true,t,cost_i);
        if (!ok) { call(fallback_purchase.p,{name,count}); continue; }
        Ref bought=number(low), cost=number(cost_i), million=number(1000000);
        Ref price=divide(cost.p,million.p), payment=rounded_money(price.p);
        Ref remaining_stock=minus(stock.p,bought.p), remaining_wallet=minus(current_wallet.p,payment.p);
        Ref wallet_rounded=rounded_money(remaining_wallet.p);
        put(entry.p,"amount",remaining_stock.p);
        set(pop.p,"household_stones",wallet_rounded.p);
        Ref treasury=attr(market,"coins"), revenue=plus(treasury.p,payment.p);
        set(market,"coins",revenue.p);
    }
    Ref final_wallet=attr(pop.p,"household_stones"), tax=minimum(levy.p,final_wallet.p);
    Ref after_tax=minus(final_wallet.p,tax.p), rounded_tax=rounded_money(after_tax.p);
    set(pop.p,"household_stones",rounded_tax.p);
    Ref treasury=attr(market,"coins"), taxed_treasury=plus(treasury.p,tax.p);
    set(market,"coins",taxed_treasury.p);
    Py_RETURN_NONE;
}
} // namespace market_flow

static PyObject* py_market_day(PyObject*, PyObject* args) {
    try { return market_flow::apply(args); }
    catch (const market_flow::Error&) { return nullptr; }
    catch (const std::bad_alloc&) { return PyErr_NoMemory(); }
}
