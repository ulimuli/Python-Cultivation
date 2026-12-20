#pragma once
// Pure numeric regional-day packet. Python objects are read before calculation
// and committed only when the entire bounded packet succeeds. A partial owner
// shortage requests the established range-splitting implementation unchanged.
#include <charconv>
#include <cmath>
#include <cstring>
#include <numeric>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>
#include "clock_slots.h"

namespace economy_packet {
using namespace market_flow;
static constexpr double EXACT=4503599627370496.0;
struct Unsupported {};
static void need(bool ok) { if (!ok) throw Unsupported(); }
static I read_int(PyObject* value) {
    I out;
    if (!integer(value,out)) { if (PyErr_Occurred()) throw Error(); throw Unsupported(); }
    return out;
}
static I integer_attr(PyObject* object,const char* key) { Ref value=attr(object,key); return read_int(value.p); }
static I integer_item(PyObject* object,const char* key) { Ref value=item(object,key); return read_int(value.p); }
static I nonnegative(I value) { need(value>=0); return value; }
static I sum(I a,I b) { I out; need(add(a,b,out)); return out; }
static I product(I a,I b) { I out; need(mul(a,b,out)); return out; }
static double bounded(double value) { need(std::isfinite(value)&&std::abs(value)<=EXACT); return value; }
static double round_decimal(double value,int digits) {
    bounded(value);
    char text[128];
    auto rendered=std::to_chars(text,text+sizeof(text),value,std::chars_format::fixed,digits);
    need(rendered.ec==std::errc());
    double result;
    auto parsed=std::from_chars(text,rendered.ptr,result,std::chars_format::fixed);
    need(parsed.ec==std::errc()&&parsed.ptr==rendered.ptr);
    return result==0?0:result;
}
static double money_value(double value) {
    bounded(value);
    double scaled=value*1000000.0;
    if(std::isfinite(scaled)&&std::abs(scaled)<=EXACT){
        double nearest=std::nearbyint(scaled);
        // Multiplication can move a true decimal half across its boundary.
        // Use the inexpensive path only when even a full relative epsilon
        // cannot cross that boundary; ambiguous halves retain exact rendering.
        double margin=0.5-std::abs(scaled-nearest);
        if(margin>std::abs(scaled)*std::numeric_limits<double>::epsilon())
            return nearest/1000000.0;
    }
    return round_decimal(value,6);
}
static double read_money(PyObject* value) {
    double out=PyFloat_AsDouble(value);
    if (PyErr_Occurred()) throw Error();
    need(out>=0); return bounded(out);
}
static Ref money_object(double value) {
    if (std::trunc(value)==value) return number(static_cast<I>(value));
    return Ref(PyFloat_FromDouble(value));
}
static I micros(double value) {
    double scaled=bounded(value*1000000.0);
    return static_cast<I>(std::nearbyint(scaled));
}
static double stones(I micro) {
    need(micro>=0&&static_cast<double>(micro)<=EXACT);
    return money_value(static_cast<double>(micro)/1000000.0);
}
struct Accumulator {
    double hi=0,lo=0;
    void add_value(double x) {
        double total=bounded(hi+x);
        if (std::abs(hi)>=std::abs(x)) lo+=(hi-total)+x;
        else lo+=(x-total)+hi;
        hi=total;
    }
    double value() const { return hi+lo; }
};
struct Cell {
    Ref name,entry;
    std::string_view key;
    I amount=0,value=0,rank=0,rarity=0,demand=0,growth=0;
    I pantry=0;
    bool pantry_touched=false;
    int local=11;
    Terms terms{};
    Cell(Ref&& n,Ref&& e):name(std::move(n)),entry(std::move(e)){}
};
struct Schedule {
    Ref object;
    I count=0,next=0,missed=0,interval=0,grace=0,units=0;
    I next_after=0,missed_after=0,consumed=0,unmet=0,lost=0;
    bool dead=false,hungry=false,primary=false,dead_after=false,hungry_after=false;
    bool consumed_key=false,changed=false;
    size_t cell=0;
    explicit Schedule(Ref&& o):object(std::move(o)){}
};
struct StandingOrder {
    Ref name,row;
    I remaining,price;size_t cell;bool food;
    StandingOrder(Ref&& n,Ref&& r):name(std::move(n)),row(std::move(r)){}
};
static bool truth(PyObject* value) { int yes=PyObject_IsTrue(value); if(yes<0)throw Error();return yes!=0; }
static bool ordinary_methods(PyObject* object,const char* cls,std::initializer_list<const char*> names) {
    if(std::strcmp(Py_TYPE(object)->tp_name,cls)||Py_TYPE(object)->tp_getattro!=PyObject_GenericGetAttr)return false;
    Ref instance(PyObject_GenericGetDict(object,nullptr));
    if(!instance.p)throw Error();
    const size_t cls_length=std::strlen(cls);
    for(const char* name:names) {
        // Inspect the existing function descriptor, rather than allocating a
        // bound method and attribute-name objects for every field of every
        // economic packet. Instance overrides retain the Python reference.
        Ref key=field(name);
        if(PyDict_GetItem(instance.p,key.p))return false;
        PyObject* method=PyDict_GetItem(Py_TYPE(object)->tp_dict,key.p);
        if(!method||!PyFunction_Check(method))return false;
        auto* function=reinterpret_cast<PyFunctionObject*>(method);
        PyObject* annotations=function->func_dict;
        if(annotations){Ref wrapped=field("__wrapped__");if(PyDict_GetItem(annotations,wrapped.p))return false;}
        PyObject* qualname=function->func_qualname;const size_t name_length=std::strlen(name);
        if(!PyUnicode_Check(qualname)||!PyUnicode_IS_ASCII(qualname)||
           PyUnicode_GET_LENGTH(qualname)!=static_cast<Py_ssize_t>(cls_length+name_length+1))return false;
        const auto* text=PyUnicode_1BYTE_DATA(qualname);
        // Exact live metadata check without constructing a temporary heap
        // string for every guarded method of every economic packet.
        if(std::memcmp(text,cls,cls_length)||text[cls_length]!='.'||
           std::memcmp(text+cls_length+1,name,name_length))return false;
    }
    return true;
}
static bool ordinary_gu(PyObject* gu) {
    return ordinary_methods(gu,"ResidentGu",{"advance_day","_feed_all","_starve_all",
        "_settled_clocks","feeding_due","demand","reconcile","_ensure_schedules"});
}
struct Packet {
    PyObject *market,*population,*residents;
    Ref goods,gu,templates,capacity_object,specialty,total_object;
    std::vector<Cell> cells;
    std::vector<Schedule> schedules;
    clock_fields::Slots clocks;
    // Each view points into its Cell.name's immutable Unicode UTF-8 buffer.
    // Cells retain those objects until after this index is destroyed.
    std::unordered_map<std::string_view,size_t> indexes;
    I day,now,gu_day,total,capacity,food,food_after,unfed_delta=0,exports=0,duration=1;
    I normal_output,harvest,levy=1,progress_after=0,carry=0,rank=1,period=1,old_progress=0,site_units=0,site_rank=1;
    bool rare_site=false;
    I lost_delta=0;
    bool city=false,funded=true,availability_changed=false,missing_changed=false;
    bool weekly=false;
    double wallet=0,treasury=0;
    size_t food_cell,normal_cell,special_cell;
    size_t rank_cells[3]{};
    size_t household_cells[5]; I household_need[5]{};
    I keepers[3]{};
    Ref product_name,progress,gu_progress,pantry;
    Ref orderbook;
    std::vector<StandingOrder> orders;
    bool contracted=false;

    Packet(PyObject* m,PyObject* p,PyObject* r,I d,PyObject* keeper_input=nullptr,bool quiet=false):market(m),population(p),residents(r),
        goods(attr(m,"goods")),gu(attr(m,"resident_gu")),templates(attr(gu.p,"templates")),
        capacity_object(attr(m,"capacity")),specialty(attr(m,"specialty")),total_object(attr(p,"total")),
        day(d),now(product(d,86400)),gu_day(integer_attr(gu.p,"day")),total(nonnegative(read_int(total_object.p))),
        capacity(nonnegative(read_int(capacity_object.p))),food(nonnegative(integer_attr(p,"food"))),
        normal_output(nonnegative(integer_item(r,"normal_output"))),harvest(nonnegative(integer_item(r,"harvest"))),
        product_name(item(attr(m,"product").p,"item")),progress(attr(m,"production_progress")),
        gu_progress(attr(m,"gu_progress")) {
        need(day%30!=0&&ordinary_gu(gu.p));
        cells.reserve(12);
        need(ordinary_methods(m,"TribeMarket",{"household_demand","expected_household_cost",
            "price_target","_dynamic_quote_terms","price","quote","household_quote",
            "purchase_for_households","record_gu_growth"}));
        PyObject* interval_object=PyObject_GetAttrString(m,"household_interval");
        if(!interval_object&&!PyErr_ExceptionMatches(PyExc_AttributeError))throw Error();
        if(!interval_object)PyErr_Clear();
        Ref interval(interval_object?interval_object:PyLong_FromLong(1));
        I trading_interval=nonnegative(read_int(interval.p));need(trading_interval>0);
        weekly=trading_interval>1;
        if(quiet)need(ordinary_methods(p,"VillagePopulation",{"working_jobs"}));
        I initial_day=integer_attr(p,"day");need(initial_day>=0&&day>initial_day);
        duration=day-initial_day;
        if(duration>1){
            need(quiet&&weekly&&day/30==initial_day/30&&gu_day==initial_day&&integer_attr(m,"last_day")==initial_day);
        }
        if(weekly){
            need(day<integer_attr(m,"household_next_trade"));
            pantry=attr(m,"household_pantry");need(PyDict_Check(pantry.p));
            Ref book=attr(m,"monthly_prices");contracted=book.p!=Py_None;
            if(contracted){
                wallet=read_money(attr(p,"household_stones").p);treasury=read_money(attr(m,"coins").p);
                need(wallet*1000000.0<=EXACT&&treasury*1000000.0<=EXACT);
                orderbook=attr(m,"household_orders");need(PyDict_Check(orderbook.p));
            }
        }else{
            Ref wallet_object=attr(p,"household_stones"),treasury_object=attr(m,"coins");
            wallet=read_money(wallet_object.p); treasury=read_money(treasury_object.p);
            need(wallet*1000000.0<=EXACT&&treasury*1000000.0<=EXACT);
        }
        PyObject* city_value=PyObject_GetAttrString(m,"market_city");
        if (!city_value) { if(!PyErr_ExceptionMatches(PyExc_AttributeError))throw Error();PyErr_Clear(); }
        else { Ref v(city_value); city=truth(v.p); }
        Ref food_name(PyUnicode_FromString("Normal Common Food path materials"));
        Ref normal_name(PyUnicode_FromFormat("Normal Common %U materials",specialty.p));
        food_cell=cell(food_name.p); normal_cell=cell(normal_name.p); special_cell=cell(product_name.p);
        if(!weekly){
            Ref household_jobs=item(r,"jobs");
            I artisans=job(household_jobs.p,"Artisan"),farmers=job(household_jobs.p,"Farmer");
            const char* paths[]={"Wood path","Metal path","Earth path","Water path","Fire path"};
            I needs[]={total/100,sum(artisans,farmers)/20,total/250,total/100,total/100};
            for(int i=0;i<5;++i) { Ref n(PyUnicode_FromFormat("Normal Common %s materials",paths[i]));
                household_cells[i]=cell(n.p); household_need[i]=needs[i];
                cells[household_cells[i]].demand=sum(cells[household_cells[i]].demand,product(needs[i],30)); }
            Ref ranks=item(r,"ranks"); I cultivators=0; PyObject *key,*value; Py_ssize_t at=0;
            while(PyDict_Next(ranks.p,&at,&key,&value))if(truth(key))cultivators=sum(cultivators,nonnegative(read_int(value)));
            levy=std::max<I>(1,cultivators/500);
        }
        Ref jobs_method=attr(p,"working_jobs"),target=number(day);
        for(int rank=1;rank<=3;++rank) {
            if(keeper_input)keepers[rank-1]=nonnegative(read_int(PyTuple_GET_ITEM(keeper_input,rank-1)));
            else{Ref ranking=number(rank);Ref jobs=call(jobs_method.p,{target.p,ranking.p,Py_True});
                keepers[rank-1]=job(jobs.p,"Resource keeper");}
            if(keepers[rank-1]){Ref n(PyUnicode_FromFormat("Rank %d Common %U materials",rank,specialty.p));rank_cells[rank-1]=cell(n.p);} }
        carry=nonnegative(integer_attr(p,"food_export_carry"));
        rank=integer_attr(m,"rank");need(rank>=1&&rank<=3);
        Ref periods=attr(m,"production_periods"),period_value=indexed(periods.p,product_name.p);
        period=nonnegative(read_int(period_value.p));need(period>0);
        PyObject* old=PyDict_GetItemWithError(progress.p,product_name.p);if(!old&&PyErr_Occurred())throw Error();
        old_progress=old?nonnegative(read_int(old)):0;
        Ref site=attr(m,"product"),site_rarity=item(site.p,"rarity");site_rank=integer_item(site.p,"rank");
        rare_site=PyUnicode_CompareWithASCIIString(site_rarity.p,"Common")!=0;
        if(rare_site){Ref production=attr(m,"production"),units=indexed(production.p,product_name.p);site_units=nonnegative(read_int(units.p));}
        Ref ensure=attr(gu.p,"_ensure_schedules");call(ensure.p,{});
        Ref rows=attr(gu.p,"_schedules");need(PyTuple_Check(rows.p));
        schedules.reserve(PyTuple_GET_SIZE(rows.p));
        clocks.reset(PyTuple_GET_SIZE(rows.p)?PyTuple_GET_ITEM(rows.p,0):nullptr);
        for(Py_ssize_t i=0;i<PyTuple_GET_SIZE(rows.p);++i) {
            Schedule s(hold(PyTuple_GET_ITEM(rows.p,i)));
            using Fields=clock_fields::Slots;
            Ref name=clocks.get(s.object.p,Fields::NAME),template_name=clocks.get(s.object.p,Fields::TEMPLATE);
            Ref terms=indexed(templates.p,template_name.p),dead=clocks.get(s.object.p,Fields::DEAD),missed=clocks.get(s.object.p,Fields::MISSED);
            s.cell=cell(name.p);s.count=nonnegative(read_int(clocks.get(s.object.p,Fields::COUNT).p));
            s.next=read_int(clocks.get(s.object.p,Fields::NEXT).p);s.dead=truth(dead.p);s.hungry=missed.p!=Py_None;
            s.missed=s.hungry?read_int(missed.p):0;s.primary=truth(clocks.get(s.object.p,Fields::PRIMARY).p);
            s.interval=product(nonnegative(integer_item(terms.p,"interval_hours")),3600);
            s.grace=product(nonnegative(integer_item(terms.p,"grace_hours")),3600);
            s.units=nonnegative(integer_item(terms.p,"amount")); need(s.interval>0);
            s.next_after=s.next;s.dead_after=s.dead;s.hungry_after=s.hungry;s.missed_after=s.missed;
            if(!weekly){
                I demand=s.count;
                if(!s.dead) {
                    I start=std::max(product(gu_day,86400),s.next),end=product(sum(gu_day,30),86400);
                    I meals=end<start?0:sum((end-start)/s.interval,1);
                    demand=product(product(meals,s.count),s.units);
                }
                cells[s.cell].demand=sum(cells[s.cell].demand,demand);
            }
            schedules.push_back(std::move(s));
        }
        if(contracted){
            PyObject *name,*row;Py_ssize_t at=0;
            while(PyDict_Next(orderbook.p,&at,&name,&row)){
                StandingOrder order(hold(name),hold(row));order.cell=cell(name);
                order.remaining=nonnegative(integer_item(row,"quantity"));order.price=nonnegative(integer_item(row,"price"));
                need(order.price>0);order.food=truth(item(row,"food").p);orders.push_back(std::move(order));
            }
        }
    }
    static I job(PyObject* jobs,const char* name) { PyObject* found=PyDict_GetItemString(jobs,name);return found?nonnegative(read_int(found)):0; }
    size_t cell(PyObject* name) {
        const char* utf8=PyUnicode_AsUTF8(name);if(!utf8)throw Error();
        std::string_view key(utf8);
        if(indexes.empty()){
            for(size_t i=0;i<cells.size();++i)if(cells[i].name.p==name||cells[i].key==key)return i;
        }else{auto known=indexes.find(key);if(known!=indexes.end())return known->second;}
        PyObject* entry=PyDict_GetItemWithError(goods.p,name);if(!entry){if(PyErr_Occurred())throw Error();throw Unsupported();}
        Cell c(hold(name),hold(entry));c.key=key;c.amount=nonnegative(integer_item(entry,"amount"));
        if(weekly){
            PyObject* held=PyDict_GetItemWithError(pantry.p,name);if(!held&&PyErr_Occurred())throw Error();
            c.pantry=held?nonnegative(read_int(held)):0;
            return append_cell(std::move(c));
        }
        c.rank=integer_item(entry,"rank");need(c.rank>=0&&c.rank<=9);
        Ref rarity=item(entry,"rarity"),category=item(entry,"category"),price=item(entry,"value");
        const char* rare=PyUnicode_AsUTF8(rarity.p);if(!rare)throw Error();
        if(!std::strcmp(rare,"Common"))c.rarity=0;else if(!std::strcmp(rare,"Uncommon"))c.rarity=1;
        else if(!std::strcmp(rare,"Rare"))c.rarity=2;else throw Unsupported();
        double cost=PyFloat_AsDouble(price.p);if(PyErr_Occurred())throw Error();need(cost>=0);
        c.value=micros(cost);c.local=compare(category.p,specialty.p,Py_EQ)?9:11;
        return append_cell(std::move(c));
    }
    size_t append_cell(Cell&& value){
        size_t index=cells.size();cells.push_back(std::move(value));
        // Most settlements need fewer than sixteen materials. Avoid heap
        // nodes entirely there; larger imported inventories retain hashing.
        if(cells.size()==16){indexes.reserve(32);for(size_t i=0;i<cells.size();++i)indexes.emplace(cells[i].key,i);}
        else if(!indexes.empty())indexes.emplace(cells.back().key,index);
        return index;
    }
    void output(size_t index,I amount) {
        need(amount>=0);Cell& c=cells[index];
        c.amount=c.amount>=capacity||amount>=capacity-c.amount?capacity:c.amount+amount;
    }
    void curve(Cell& c) {
        I scale=10;for(I i=0;i<c.rank;++i)scale=product(scale,5);
        I rarity_scale=c.rarity==0?1:c.rarity==1?3:8;
        I baseline=std::max<I>(25,total/scale)/rarity_scale;if(city)baseline=product(baseline,3);
        I target=std::min(capacity,std::max<I>(25,std::max(baseline,c.demand)));need(target>0);
        I raw=product(c.value,c.local*3),common=std::gcd(raw,static_cast<I>(25));
        I denominator=25/common,numerator=raw/common;
        c.terms={numerator,product(denominator,target),product(51,target)/40,
            std::max<I>(1,sum(product(18,numerator),product(20,denominator))/product(40,denominator)),target};
    }
    I cost(size_t index,I count) { I value;need(quote(count,cells[index].amount,true,cells[index].terms,value));return nonnegative(value); }
    double expected(size_t index,I count) {
        I available=std::min(count,cells[index].amount),price;
        need(quote(1,0,true,cells[index].terms,price)); price=std::max<I>(1,price);
        // Preserve price()->money()->round(price*1e6) before missing imports.
        price=micros(stones(price));
        return stones(sum(cost(index,available),product(count-available,price)));
    }
    void transfer(I payment) {
        double price=stones(payment);
        wallet=money_value(bounded(wallet-price));treasury=money_value(bounded(treasury+price));need(wallet>=0);
    }
    void fulfill_orders(){
        for(auto& order:orders){
            auto& c=cells[order.cell];
            I count=std::min({order.remaining,c.amount,micros(wallet)/order.price});
            if(!count)continue;
            need(!(order.food&&duration>1&&sum(harvest,food)<total));
            I cost=product(count,order.price);transfer(cost);c.amount-=count;order.remaining-=count;
            if(order.food)food_after=sum(food_after,count);
            else{c.pantry=sum(c.pantry,count);c.pantry_touched=true;}
        }
    }
    void calculate() {
        I balance=sum(food,product(harvest-total,duration)),food_capacity=product(total,90);
        if(duration>1){need(balance>=0&&carry==0);need(normal_cell!=food_cell||normal_output==0);}
        unfed_delta=balance<0?-balance:0;food_after=std::max<I>(0,std::min(food_capacity,balance));
        exports=sum(std::max<I>(0,balance-food_capacity),carry);
        output(food_cell,exports);
        I normal_total=product(normal_output,duration);
        if(normal_cell!=food_cell||normal_total==exports)output(normal_cell,normal_total);
        bool fed=sum(harvest,food)>=total;
        for(int rank=1;rank<=3;++rank)if(fed&&keepers[rank-1]){
            size_t index=rank_cells[rank-1];I amount=product(product(keepers[rank-1],12),duration);output(index,amount);
            cells[index].growth=sum(cells[index].growth,amount);
        }
        I productive=(fed&&keepers[rank-1])?duration:0;
        productive=sum(productive,old_progress);progress_after=productive%period;
        if(rare_site) {
            I amount=product(productive/period,site_units);output(special_cell,amount);
            if(site_rank>=1&&site_rank<=3)
                cells[special_cell].growth=sum(cells[special_cell].growth,amount);
        }
        if(weekly){
            need(duration==1||orders.empty());
            fulfill_orders();
            std::vector<I> feeding(cells.size(),0);
            bool prepaid=true;
            for(Schedule& s:schedules)if(!s.dead&&s.next<=now){
                if(s.hungry){prepaid=false;continue;}
                I meals=sum((now-s.next)/s.interval,1);
                feeding[s.cell]=sum(feeding[s.cell],product(product(s.count,s.units),meals));
                if(feeding[s.cell]>cells[s.cell].pantry)prepaid=false;
            }
            if(!prepaid){
                need(contracted&&duration==1);
                for(auto& s:schedules)if(!s.dead&&s.next<=now)need(cells[s.cell].pantry==0);
                for(auto& s:schedules)if(!s.dead&&s.next<=now){
                    s.changed=true;
                    if(s.hungry&&now>=sum(s.missed,s.grace)){
                        s.dead_after=true;s.hungry_after=false;s.lost=s.count;
                    }else{
                        s.consumed_key=true;s.unmet=product(s.count,s.units);s.hungry_after=true;
                        s.missed_after=s.hungry?s.missed:s.next;
                        if(now>=sum(s.missed_after,s.grace)){s.dead_after=true;s.hungry_after=false;s.lost=s.count;}
                    }
                    lost_delta=sum(lost_delta,s.lost);missing_changed|=s.dead_after;
                    availability_changed|=s.primary&&(s.dead_after!=s.dead||s.hungry_after!=s.hungry);
                }
                funded=false;return;
            }
            for(size_t i=0;i<cells.size();++i)if(feeding[i]){
                cells[i].pantry-=feeding[i];cells[i].pantry_touched=true;
            }
            for(Schedule& s:schedules)if(!s.dead&&s.next<=now){
                I meals=sum((now-s.next)/s.interval,1);
                s.next_after=sum(s.next,product(meals,s.interval));
                s.consumed=product(product(s.count,s.units),meals);s.consumed_key=true;s.changed=true;
            }
            return;
        }
        for(Cell& c:cells)curve(c);
        std::vector<I> needs(cells.size(),0);std::vector<size_t> due_order;
        for(Schedule& s:schedules)if(!s.dead&&s.next<=now) {
            I meals=s.hungry?(now<sum(s.missed,s.grace)?1:0):sum((now-s.next)/s.interval,1);
            if(!needs[s.cell])due_order.push_back(s.cell);
            needs[s.cell]=sum(needs[s.cell],product(product(s.count,s.units),meals));
        }
        // feeding_due() retains each material once, even if the first due range
        // is already past grace and contributes zero meals.
        std::vector<bool> seen(cells.size(),false);Accumulator upkeep,equipment;
        for(Schedule& s:schedules)if(!s.dead&&s.next<=now&&!seen[s.cell]) {
            seen[s.cell]=true;upkeep.add_value(expected(s.cell,needs[s.cell]));
        }
        for(int i=0;i<5;++i)equipment.add_value(expected(household_cells[i],household_need[i]));
        double wage=money_value(bounded(bounded(upkeep.value()+equipment.value())+static_cast<double>(levy)));
        double paid=std::min(wage,treasury);
        // PrimevalWallet.coins rounds every assignment, including +=/-=.
        treasury=money_value(bounded(treasury-paid));wallet=money_value(bounded(wallet+paid));
        I budget=micros(wallet),total_cost=0;
        std::vector<I> feeding(cells.size(),0),feeding_cost(cells.size(),0);
        std::vector<size_t> food_order;std::fill(seen.begin(),seen.end(),false);
        for(Schedule& s:schedules)if(!s.dead&&s.next<=now) {
            if(s.hungry)funded=false;
            I meals=sum((now-s.next)/s.interval,1);
            if(!seen[s.cell]){food_order.push_back(s.cell);seen[s.cell]=true;}
            feeding[s.cell]=sum(feeding[s.cell],product(product(s.count,s.units),meals));
            if(feeding[s.cell]>cells[s.cell].amount)funded=false;
        }
        if(funded)for(size_t index:food_order) {
            feeding_cost[index]=cost(index,feeding[index]);total_cost=sum(total_cost,feeding_cost[index]);
        }
        if(funded&&total_cost>budget)funded=false;
        if(funded) {
            for(size_t index:food_order){need(feeding_cost[index]<=micros(wallet));transfer(feeding_cost[index]);cells[index].amount-=feeding[index];}
            for(Schedule& s:schedules)if(!s.dead&&s.next<=now) {
                I meals=sum((now-s.next)/s.interval,1);s.next_after=sum(s.next,product(meals,s.interval));
                s.consumed=product(product(s.count,s.units),meals);s.consumed_key=true;s.changed=true;
            }
        } else {
            bool any_food=false;for(Schedule& s:schedules)if(!s.dead&&s.next<=now&&cells[s.cell].amount)any_food=true;
            need(!(wallet>0&&any_food));
            for(Schedule& s:schedules)if(!s.dead&&s.next<=now) {
                s.changed=true;
                if(s.hungry&&now>=sum(s.missed,s.grace)) { s.dead_after=true;s.hungry_after=false;s.lost=s.count; }
                else {
                    s.consumed_key=true;s.unmet=product(s.count,s.units);
                    s.hungry_after=true;s.missed_after=s.hungry?s.missed:s.next;
                    if(now>=sum(s.missed_after,s.grace)){s.dead_after=true;s.hungry_after=false;s.lost=s.count;}
                }
                lost_delta=sum(lost_delta,s.lost);missing_changed|=s.dead_after;
                availability_changed|=s.primary&&(s.dead_after!=s.dead||s.hungry_after!=s.hungry);
            }
        }
        for(int i=0;i<5;++i) {
            Cell& c=cells[household_cells[i]];I high=std::min(household_need[i],c.amount),low=0,cost_value=0;
            budget=micros(wallet);if(!high||budget<=0)continue;
            need(quote(high,c.amount,true,c.terms,cost_value));if(cost_value<=budget)low=high;
            while(low<high){I middle=low+(high-low)/2+(high-low)%2;need(quote(middle,c.amount,true,c.terms,cost_value));
                if(cost_value<=budget)low=middle;else high=middle-1;}
            need(quote(low,c.amount,true,c.terms,cost_value));transfer(cost_value);c.amount-=low;
        }
        double tax=std::min(static_cast<double>(levy),wallet);
        wallet=money_value(bounded(wallet-tax));treasury=money_value(bounded(treasury+tax));
    }
    void commit(bool accrue_payroll=true) {
        Ref payroll=attr(market,"payroll");
        if(accrue_payroll&&payroll.p!=Py_None){Ref apply=attr(market,"_accrue_payroll"),at=number(day);call(apply.p,{at.p,residents});}
        Ref value=number(food_after);set(population,"food",value.p);
        Ref old_unfed=attr(population,"unfed"),delta=number(unfed_delta),unfed=plus(old_unfed.p,delta.p);
        set(population,"unfed",unfed.p);Ref zero=number(0);set(population,"food_export_carry",zero.p);
        for(Cell& c:cells) { Ref amount=number(c.amount);put(c.entry.p,"amount",amount.p);
            if(c.pantry_touched){Ref held=number(c.pantry);put_index(pantry.p,c.name.p,held.p);}
            if(c.growth){Ref growth=number(c.growth);add_counter(gu_progress.p,c.name.p,growth.p);} }
        Ref remainder=number(progress_after);put_index(progress.p,product_name.p,remainder.p);
        Ref consumed=attr(gu.p,"consumed"),unmet=attr(gu.p,"unmet"),plain=attr(gu.p,"_write_plain_clock");
        clocks.reset(schedules.empty()?nullptr:schedules[0].object.p);
        for(Schedule& s:schedules)if(s.changed) {
            using Fields=clock_fields::Slots;
            Ref next=number(s.next_after);clocks.put(s.object.p,Fields::NEXT,next.p);
            clocks.put(s.object.p,Fields::DEAD,s.dead_after?Py_True:Py_False);
            if(s.hungry_after){Ref missed=number(s.missed_after);clocks.put(s.object.p,Fields::MISSED,missed.p);}
            else clocks.put(s.object.p,Fields::MISSED,Py_None);
            call(plain.p,{s.object.p});
            if(s.consumed_key){Ref n=number(s.consumed);add_counter(consumed.p,cells[s.cell].name.p,n.p);}
            if(s.unmet){Ref n=number(s.unmet);add_counter(unmet.p,cells[s.cell].name.p,n.p);}
        }
        if(lost_delta){Ref before=attr(gu.p,"lost"),delta_lost=number(lost_delta),after=plus(before.p,delta_lost.p);set(gu.p,"lost",after.p);}
        Ref target=number(day),settled=attr(gu.p,"_settled_clocks");
        if(funded){set(gu.p,"day",target.p);call(settled.p,{});}
        else{call(settled.p,{availability_changed?Py_True:Py_False,missing_changed?Py_True:Py_False});set(gu.p,"day",target.p);}
        if(!weekly||contracted){
            Ref wallet_value=money_object(wallet),coins_value=money_object(treasury);
            set(population,"household_stones",wallet_value.p);set(market,"coins",coins_value.p);
        }
        for(auto& order:orders){
            if(order.remaining){Ref remaining=number(order.remaining);put(order.row.p,"quantity",remaining.p);}
            else if(PyDict_DelItem(orderbook.p,order.name.p)<0)throw Error();
        }
        set(population,"day",target.p);set(market,"last_day",target.p);
    }
};
static PyObject* run(PyObject* market,PyObject* population,PyObject* residents,I day,PyObject* keeper_input=nullptr,bool quiet=false) {
    try {
        Packet packet(market,population,residents,day,keeper_input,quiet);
        { NumericSection threads;packet.calculate(); }
        packet.commit();
        Py_RETURN_NONE;
    } catch(const Unsupported&) { Py_RETURN_NOTIMPLEMENTED; }
}
} // namespace economy_packet

static PyObject* py_packet_money(PyObject*,PyObject* args) {
    double value;if(!PyArg_ParseTuple(args,"d",&value))return nullptr;
    try{return economy_packet::money_object(economy_packet::money_value(value)).take();}
    catch(const economy_packet::Unsupported&){Py_RETURN_NOTIMPLEMENTED;}
    catch(const market_flow::Error&){return nullptr;}
}
static PyObject* py_market_packet(PyObject*,PyObject* args) {
    PyObject *market,*population,*residents;long long day;
    if(!PyArg_ParseTuple(args,"OOOL",&market,&population,&residents,&day))return nullptr;
    try{return economy_packet::run(market,population,residents,static_cast<I>(day));}
    catch(const market_flow::Error&){return nullptr;}
    catch(const std::bad_alloc&){return PyErr_NoMemory();}
}
static PyObject* py_market_quiet(PyObject*,PyObject* args) {
    PyObject *market,*population,*residents,*day_object;
    if(!PyArg_ParseTuple(args,"OOOO",&market,&population,&residents,&day_object))return nullptr;
    I day;if(!integer(day_object,day)){if(PyErr_Occurred())return nullptr;Py_RETURN_NOTIMPLEMENTED;}
    try{return economy_packet::run(market,population,residents,day,nullptr,true);}
    catch(const market_flow::Error&){return nullptr;}
    catch(const std::bad_alloc&){return PyErr_NoMemory();}
}
