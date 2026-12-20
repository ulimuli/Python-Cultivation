// Exact partial resident-Gu meals over owner ranges. Inputs and quotes are
// captured before a bounded numeric transaction; unsupported inputs never
// partly spend stocks or money. The final order matches _compact(slot,first).
#pragma once
#include <algorithm>
#include <map>
#include <memory>
#include <tuple>
#include <vector>

namespace gu_feed {
using namespace market_flow;
using economy_packet::need;
using economy_packet::nonnegative;
using economy_packet::read_int;
using economy_packet::sum;
using economy_packet::product;
using economy_packet::bounded;
using economy_packet::money_value;
using economy_packet::money_object;
using economy_packet::micros;
using economy_packet::stones;
static Ref raw_field(PyObject* object,PyObject* key){
    PyObject* value=PyDict_GetItemWithError(object,key);
    if(!value){if(!PyErr_Occurred())PyErr_SetObject(PyExc_KeyError,key);throw Error();}
    return hold(value);
}
struct Range { size_t layout; I first,count,next,missed; bool dead,hungry; size_t origin; bool pristine=true; };
struct Cell {
    Ref name,entry;
    Terms terms{};
    I stock=0,pantry=0,consumed=0,unmet=0;
    bool consumed_key=false,unmet_key=false,pantry_present=false;
    Cell(Ref&& n,Ref&& e):name(std::move(n)),entry(std::move(e)){}
    Cell(const Cell& source):name(hold(source.name.p)),entry(hold(source.entry.p)){}
    Cell(Cell&&) noexcept=default;
};
struct Layout {
    Ref source,key;
    I slot,rank,interval,grace,units;
    size_t cell,kind;
    Layout(Ref&& s,Ref&& k):source(std::move(s)),key(std::move(k)){}
    Layout(const Layout& other):source(hold(other.source.p)),key(hold(other.key.p)),slot(other.slot),
        rank(other.rank),interval(other.interval),grace(other.grace),units(other.units),cell(other.cell),kind(other.kind){}
    Layout(Layout&&) noexcept=default;
};
struct Cache {
    I revision;
    Ref template_stamp;
    std::vector<Layout> layouts;
    std::vector<Cell> cells;
    std::vector<Range> rows;
    Cache(I r,Ref&& stamp):revision(r),template_stamp(std::move(stamp)){}
};
constexpr const char* cache_name="cultivation.gu.partial-ranges.v1";
static void destroy_cache(PyObject* capsule){
    auto* cache=static_cast<Cache*>(PyCapsule_GetPointer(capsule,cache_name));
    if(cache)delete cache;
}
struct ScheduleGroup {
    Ref schedule,plain,next,missed;
    I count=0;
    bool primary=false;
    explicit ScheduleGroup(Ref&& object):schedule(std::move(object)),plain(PyList_New(0)),
        next(attr(schedule.p,"next_feed")),missed(attr(schedule.p,"missed_since")){}
};
struct Kernel {
    PyObject* gu;
    I day,now,lost;
    double wallet,coins;
    bool cached_geometry=false,weekly=false,contracted=false;
    Ref market,population,templates,bands,plain_class,schedule_class,old_signature,private_food;
    std::vector<Layout> layouts;
    std::vector<Cell> cells;
    std::vector<Range> input,result;
    std::vector<size_t> consumed_order,unmet_order;

    Kernel(PyObject* owner,I target):gu(owner),day(target),now(product(target,86400)),
        market(attr(owner,"market")),population(attr(owner,"population")),templates(attr(owner,"templates")),
        bands(attr(owner,"bands")),old_signature(attr(owner,"_availability_signature")) {
        need(day>=0&&PyList_Check(bands.p));
        PyObject* calendar=PyObject_GetAttrString(market.p,"household_interval");
        if(calendar){Ref interval(calendar);weekly=read_int(interval.p)>1;}
        else{if(!PyErr_ExceptionMatches(PyExc_AttributeError))throw Error();PyErr_Clear();}
        if(weekly){private_food=attr(market.p,"household_pantry");need(PyDict_Check(private_food.p));}
        need(!std::strcmp(Py_TYPE(market.p)->tp_name,"TribeMarket")&&
             !std::strcmp(Py_TYPE(population.p)->tp_name,"VillagePopulation"));
        need(economy_packet::ordinary_methods(owner,"ResidentGu",{"_purchase","material_name","_material",
            "_compact","_ensure_schedules"}));
        need(economy_packet::ordinary_methods(market.p,"TribeMarket",{"purchase_for_households",
            "household_quote","quote","_dynamic_quote_terms","price_target"}));
        PyObject* imports_value=PyObject_GetAttrString(market.p,"imports_caravan_only");
        if(!imports_value){if(!PyErr_ExceptionMatches(PyExc_AttributeError))throw Error();PyErr_Clear();throw economy_packet::Unsupported();}
        Ref imports(imports_value);need(economy_packet::truth(imports.p));
        Ref wallet_value=attr(population.p,"household_stones"),coin_value=attr(market.p,"coins");
        wallet=economy_packet::read_money(wallet_value.p);coins=economy_packet::read_money(coin_value.p);
        contracted=attr(market.p,"monthly_prices").p!=Py_None;
        need(day%30!=0||contracted);
        need(wallet*1000000.0<=economy_packet::EXACT&&coins*1000000.0<=economy_packet::EXACT);
        lost=nonnegative(economy_packet::integer_attr(owner,"lost"));
        PyObject* module=PyDict_GetItemString(PyImport_GetModuleDict(),"resident_gu");need(module!=nullptr);
        plain_class=attr(module,"_Band");schedule_class=attr(module,"_Schedule");
        Ref dirty=attr(owner,"_schedule_dirty"),ensure=attr(owner,"_ensure_schedules");
        bool was_dirty=economy_packet::truth(dirty.p);call(ensure.p,{});
        Ref goods=attr(market.p,"goods"),
            material_name=attr(owner,"material_name"),curve=attr(market.p,"_dynamic_quote_terms"),
            multiplier(PyFloat_FromDouble(1.0));
        if(!was_dirty&&load_cache(goods.p,curve.p,multiplier.p))return;
        Ref layout_indexes(PyDict_New()),cell_indexes(PyDict_New()),kind_indexes(PyDict_New());
        Ref first_key(PyUnicode_InternFromString("first")),count_key(PyUnicode_InternFromString("count")),
            next_key(PyUnicode_InternFromString("next_feed")),missed_key(PyUnicode_InternFromString("missed_since")),
            dead_key(PyUnicode_InternFromString("dead")),slot_key(PyUnicode_InternFromString("slot")),
            template_key(PyUnicode_InternFromString("template")),path_key(PyUnicode_InternFromString("path")),
            rank_key(PyUnicode_InternFromString("rank")),rarity_key(PyUnicode_InternFromString("rarity")),
            generation_key(PyUnicode_InternFromString("generation"));
        for(Py_ssize_t index=0;index<PyList_GET_SIZE(bands.p);++index){
            PyObject* band=PyList_GET_ITEM(bands.p,index);
            need(roster_kernel::ordinary_band(band)&&PyDict_Size(band)==11);
            Ref slot=raw_field(band,slot_key.p),type=raw_field(band,template_key.p),
                path=raw_field(band,path_key.p),rank=raw_field(band,rank_key.p),
                rarity=raw_field(band,rarity_key.p),generation=raw_field(band,generation_key.p);
            need(PyUnicode_Check(type.p)&&PyUnicode_Check(path.p)&&PyUnicode_Check(rarity.p));
            Ref key(PyTuple_Pack(6,slot.p,type.p,path.p,rank.p,rarity.p,generation.p));
            PyObject* known=PyDict_GetItemWithError(layout_indexes.p,key.p);if(!known&&PyErr_Occurred())throw Error();
            size_t layout_index;
            if(known)layout_index=static_cast<size_t>(read_int(known));
            else{
                Layout layout(raw_dict_copy(band),hold(key.p));
                layout.slot=nonnegative(read_int(slot.p));layout.rank=nonnegative(read_int(rank.p));
                nonnegative(read_int(generation.p));
                Ref terms=indexed(templates.p,type.p);
                layout.interval=product(nonnegative(economy_packet::integer_item(terms.p,"interval_hours")),3600);
                layout.grace=product(nonnegative(economy_packet::integer_item(terms.p,"grace_hours")),3600);
                layout.units=nonnegative(economy_packet::integer_item(terms.p,"amount"));need(layout.interval>0&&layout.units>0);
                Ref kind_key(PyTuple_Pack(4,type.p,path.p,rank.p,rarity.p));
                PyObject* kind=PyDict_GetItemWithError(kind_indexes.p,kind_key.p);if(!kind&&PyErr_Occurred())throw Error();
                if(kind)layout.kind=static_cast<size_t>(read_int(kind));else{
                    layout.kind=static_cast<size_t>(PyDict_Size(kind_indexes.p));Ref value=number(static_cast<I>(layout.kind));
                    put_index(kind_indexes.p,kind_key.p,value.p);
                }
                Ref name=call(material_name.p,{band});
                PyObject* found=PyDict_GetItemWithError(cell_indexes.p,name.p);if(!found&&PyErr_Occurred())throw Error();
                if(found)layout.cell=static_cast<size_t>(read_int(found));
                else{
                    Ref entry=indexed(goods.p,name.p);Cell cell(hold(name.p),std::move(entry));
                    cell.stock=nonnegative(economy_packet::integer_item(cell.entry.p,"amount"));
                    read_pantry(cell);
                    Ref terms_value=call(curve.p,{cell.entry.p,Py_True,multiplier.p});need(terms_from(terms_value.p,cell.terms));
                    layout.cell=cells.size();Ref value=number(static_cast<I>(layout.cell));
                    put_index(cell_indexes.p,name.p,value.p);cells.push_back(std::move(cell));
                }
                layout_index=layouts.size();Ref value=number(static_cast<I>(layout_index));
                put_index(layout_indexes.p,key.p,value.p);layouts.push_back(std::move(layout));
            }
            bool shared=!std::strcmp(Py_TYPE(band)->tp_name,"_Band");
            Ref clock(shared?PyObject_GetAttrString(band,"_clock"):nullptr);
            if(!clock.p&&PyErr_Occurred())throw Error();
            Ref next(clock.p&&clock.p!=Py_None?attr(clock.p,"next_feed"):indexed(band,next_key.p)),
                missed(clock.p&&clock.p!=Py_None?attr(clock.p,"missed_since"):indexed(band,missed_key.p)),
                dead(clock.p&&clock.p!=Py_None?attr(clock.p,"dead"):indexed(band,dead_key.p));
            Range row{layout_index,nonnegative(read_int(raw_field(band,first_key.p).p)),
                nonnegative(read_int(raw_field(band,count_key.p).p)),read_int(next.p),
                missed.p==Py_None?0:read_int(missed.p),economy_packet::truth(dead.p),missed.p!=Py_None,
                static_cast<size_t>(index)};
            need(row.count>0&&row.next>=0&&row.missed>=0);sum(row.first,row.count);
            input.push_back(row);
        }
    }
    void read_pantry(Cell& cell){
        if(!weekly)return;
        PyObject* value=PyDict_GetItemWithError(private_food.p,cell.name.p);
        if(!value&&PyErr_Occurred())throw Error();
        cell.pantry_present=value!=nullptr;cell.pantry=value?nonnegative(read_int(value)):0;
    }
    bool load_cache(PyObject* goods,PyObject* curve,PyObject* multiplier){
        PyObject* cached=PyObject_GetAttrString(gu,"_native_partial_cache");
        if(!cached){if(!PyErr_ExceptionMatches(PyExc_AttributeError))throw Error();PyErr_Clear();return false;}
        Ref container(cached);
        if(!PyTuple_Check(container.p)||PyTuple_GET_SIZE(container.p)!=2)return false;
        PyObject* capsule=PyTuple_GET_ITEM(container.p,0),*identities=PyTuple_GET_ITEM(container.p,1);
        if(!PyCapsule_IsValid(capsule,cache_name)||!PyTuple_Check(identities)||
           PyTuple_GET_SIZE(identities)!=PyList_GET_SIZE(bands.p))return false;
        auto* cache=static_cast<Cache*>(PyCapsule_GetPointer(capsule,cache_name));
        I revision;Ref current_revision=attr(gu,"state_revision"),stamp=attr(gu,"_schedule_template_stamp");
        if(!integer(current_revision.p,revision)||revision!=cache->revision||
           !compare(stamp.p,cache->template_stamp.p,Py_EQ))return false;
        for(Py_ssize_t i=0;i<PyList_GET_SIZE(bands.p);++i)
            if(PyList_GET_ITEM(bands.p,i)!=PyTuple_GET_ITEM(identities,i))return false;
        for(const Cell& cell:cache->cells){
            PyObject* current=PyDict_GetItemWithError(goods,cell.name.p);if(!current&&PyErr_Occurred())throw Error();
            if(current!=cell.entry.p)return false;
        }
        layouts.reserve(cache->layouts.size());for(const Layout& row:cache->layouts)layouts.emplace_back(row);
        cells.reserve(cache->cells.size());for(const Cell& row:cache->cells)cells.emplace_back(row);
        input=cache->rows;
        for(Cell& cell:cells){
            cell.stock=nonnegative(economy_packet::integer_item(cell.entry.p,"amount"));
            read_pantry(cell);
            Ref terms=call(curve,{cell.entry.p,Py_True,multiplier});need(terms_from(terms.p,cell.terms));
        }
        cached_geometry=true;
        return true;
    }
    void consumed(Cell& cell,size_t index,I quantity){
        if(!cell.consumed_key){cell.consumed_key=true;consumed_order.push_back(index);}
        cell.consumed=sum(cell.consumed,quantity);
    }
    void unmet(Cell& cell,size_t index,I quantity){
        if(!cell.unmet_key){cell.unmet_key=true;unmet_order.push_back(index);}
        cell.unmet=sum(cell.unmet,quantity);
    }
    I purchase(size_t index,I count){
        Cell& cell=cells[index];I reserved=std::min(count,cell.pantry);
        cell.pantry-=reserved;
        I high=contracted?0:std::min(count-reserved,cell.stock),low=0,cost=0;
        I budget=micros(wallet);
        if(high&&budget>0){
            if(cell.terms.boundary==-1){
                need(cell.terms.floor_price>0);low=std::min(high,budget/cell.terms.floor_price);
            }else{
            need(quote(high,cell.stock,true,cell.terms,cost));
            if(cost<=budget)low=high;
            while(low<high){I middle=low+(high-low)/2+(high-low)%2;
                need(quote(middle,cell.stock,true,cell.terms,cost));
                if(cost<=budget)low=middle;else high=middle-1;
            }
            }
            need(quote(low,cell.stock,true,cell.terms,cost));
            double payment=stones(cost);
            wallet=money_value(bounded(wallet-payment));coins=money_value(bounded(coins+payment));
            need(wallet>=0);cell.stock-=low;
        }
        I bought=sum(reserved,low);consumed(cell,index,bought);return bought;
    }
    void calculate(){
        for(Range row:input){
            if(row.dead||row.next>now){result.push_back(row);continue;}
            const Layout& layout=layouts[row.layout];
            size_t iterations=0;
            while(true){
                need(++iterations<=100000);
                if(row.next>now){result.push_back(row);break;}
                if(row.hungry&&now>=sum(row.missed,layout.grace)){
                    lost=sum(lost,row.count);row.dead=true;row.hungry=false;row.missed=0;row.pristine=false;result.push_back(row);break;
                }
                I when=row.hungry?now:row.next;
                I fed=purchase(layout.cell,product(row.count,layout.units))/layout.units;
                if(fed<row.count){
                    Range hungry=row;hungry.pristine=false;hungry.first=sum(row.first,fed);hungry.count=row.count-fed;
                    hungry.missed=row.hungry?row.missed:row.next;hungry.hungry=true;
                    unmet(cells[layout.cell],layout.cell,product(hungry.count,layout.units));
                    if(now>=sum(hungry.missed,layout.grace)){
                        lost=sum(lost,hungry.count);hungry.dead=true;hungry.hungry=false;hungry.missed=0;
                    }
                    result.push_back(hungry);
                }
                if(!fed)break;
                row.pristine=false;row.count=fed;row.hungry=false;row.missed=0;row.next=sum(when,layout.interval);
            }
        }
        std::stable_sort(result.begin(),result.end(),[this](const Range& a,const Range& b){
            I sa=layouts[a.layout].slot,sb=layouts[b.layout].slot;return sa<sb||(sa==sb&&a.first<b.first);
        });
        std::vector<Range> compact;compact.reserve(result.size());
        for(const Range& row:result){
            if(!compact.empty()){
                Range& before=compact.back();
                if(before.layout==row.layout&&sum(before.first,before.count)==row.first&&before.next==row.next&&
                   before.dead==row.dead&&before.hungry==row.hungry&&(!row.hungry||before.missed==row.missed)){
                    before.pristine=false;before.count=sum(before.count,row.count);continue;
                }
            }
            compact.push_back(row);
        }
        result=std::move(compact);
        for(Range& row:result){
            const Range& before=input[row.origin];
            row.pristine=row.layout==before.layout&&row.first==before.first&&row.count==before.count&&
                row.next==before.next&&row.dead==before.dead&&row.hungry==before.hungry&&
                (!row.hungry||row.missed==before.missed);
        }
    }
    void commit(){
        // Most later shortage days change a clock or a hunger flag without
        // splitting another owner range. Keep their existing Python geometry
        // and mutate only the dynamic fields after the entire packet validates.
        bool same_geometry=result.size()==input.size(),make_signature=old_signature.p==Py_None;
        std::vector<unsigned char> reused(result.size(),0);
        for(size_t i=0;i<result.size();++i){
            const Range& row=result[i];const Range& before=input[row.origin];
            PyObject* original=PyList_GET_ITEM(bands.p,static_cast<Py_ssize_t>(row.origin));
            const char* type=Py_TYPE(original)->tp_name;
            if(row.layout==before.layout&&row.first==before.first&&row.count==before.count&&
               (!std::strcmp(type,"_PlainBand")||!std::strcmp(type,"_Band"))){
                bool owner_matches=cached_geometry;
                if(!owner_matches){Ref owner=attr(original,"_owner");owner_matches=owner.p==gu;}
                if(owner_matches)reused[i]=!std::strcmp(type,"_Band")?2:1;
            }
            if(!reused[i]||row.origin!=i)same_geometry=false;
            if(layouts[row.layout].slot==0&&(row.dead!=before.dead||row.hungry!=before.hungry))make_signature=true;
        }
        if(!same_geometry)make_signature=true;
        Ref rows=same_geometry?hold(bands.p):Ref(PyList_New(0));
        Ref primary=same_geometry?attr(gu,"primary"):Ref(PyList_New(0));
        Ref starts=same_geometry?attr(gu,"starts"):Ref(PyList_New(0));
        Ref slots=same_geometry?attr(gu,"_resident_slots"):Ref(PyDict_New());
        Ref signature_rows(make_signature?PyList_New(0):nullptr),merge_rows(same_geometry?nullptr:PyList_New(0));
        std::map<std::tuple<size_t,I,I,bool,bool>,size_t> schedule_indexes;
        std::vector<ScheduleGroup> schedule_groups;
        std::vector<size_t> row_groups;row_groups.reserve(result.size());
        Ref first_key(PyUnicode_InternFromString("first")),count_key(PyUnicode_InternFromString("count"));
        for(size_t index=0;index<result.size();++index){
            const Range& row=result[index];const Layout& layout=layouts[row.layout];
            PyObject* original=PyList_GET_ITEM(bands.p,static_cast<Py_ssize_t>(row.origin));
            Ref first=(!same_geometry||make_signature)?
                (reused[index]?hold(PyDict_GetItemWithError(original,first_key.p)):number(row.first)):Ref();
            Ref count=(!same_geometry||make_signature)?
                (reused[index]?hold(PyDict_GetItemWithError(original,count_key.p)):number(row.count)):Ref();
            Ref next,band;
            if(reused[index])band=hold(original);
            if(!band.p){
                Ref source(PyDict_Copy(layout.source.p));
                next=number(row.next);
                put(source.p,"first",first.p);put(source.p,"count",count.p);put(source.p,"next_feed",next.p);
                if(row.hungry){Ref missed=number(row.missed);put(source.p,"missed_since",missed.p);}else put(source.p,"missed_since",Py_None);
                put(source.p,"dead",row.dead?Py_True:Py_False);band=call(plain_class.p,{source.p,gu});
            }
            if(!same_geometry&&PyList_Append(rows.p,band.p)<0)throw Error();
            if(!same_geometry&&layout.slot==0){
                if(PyList_Append(primary.p,band.p)<0||PyList_Append(starts.p,first.p)<0)throw Error();
            }
            if(make_signature&&layout.slot==0){
                Ref rank=number(layout.rank),signature(PyTuple_Pack(5,first.p,count.p,rank.p,row.dead?Py_True:Py_False,row.hungry?Py_True:Py_False));
                if(PyList_Append(signature_rows.p,signature.p)<0)throw Error();
            }
            if(!same_geometry){
                Ref slot=number(layout.slot);PyObject* known=PyDict_GetItemWithError(slots.p,slot.p);
                if(!known&&PyErr_Occurred())throw Error();
                Ref pair;
                if(known)pair=hold(known);else{
                    Ref firsts(PyList_New(0)),members(PyList_New(0));pair=Ref(PyTuple_Pack(2,firsts.p,members.p));put_index(slots.p,slot.p,pair.p);
                }
                if(PyList_Append(PyTuple_GET_ITEM(pair.p,0),first.p)<0||PyList_Append(PyTuple_GET_ITEM(pair.p,1),band.p)<0)throw Error();
                if(index){const Range& before=result[index-1];
                    if(before.layout==row.layout&&sum(before.first,before.count)==row.first){
                        Ref pair(PyTuple_Pack(2,PyList_GET_ITEM(rows.p,static_cast<Py_ssize_t>(index-1)),band.p));
                        if(PyList_Append(merge_rows.p,pair.p)<0)throw Error();
                    }
                }
            }
            auto key=std::make_tuple(layout.kind,row.next,row.missed,row.dead,row.hungry);
            auto known_group=schedule_indexes.find(key);size_t group_index;
            if(known_group!=schedule_indexes.end())group_index=known_group->second;
            else{
                group_index=schedule_groups.size();schedule_indexes.emplace(key,group_index);
                Ref schedule_source;
                PyObject* schedule_band=band.p;
                if(reused[index]&&!row.pristine){
                    schedule_source=Ref(PyDict_Copy(layout.source.p));
                    Ref next_feed=number(row.next);
                    put(schedule_source.p,"next_feed",next_feed.p);
                    if(row.hungry){Ref missed=number(row.missed);put(schedule_source.p,"missed_since",missed.p);}
                    else put(schedule_source.p,"missed_since",Py_None);
                    put(schedule_source.p,"dead",row.dead?Py_True:Py_False);
                    schedule_band=schedule_source.p;
                }
                Ref schedule=call(schedule_class.p,{schedule_band,cells[layout.cell].name.p});
                schedule_groups.emplace_back(std::move(schedule));
            }
            ScheduleGroup& group=schedule_groups[group_index];
            group.count=sum(group.count,row.count);group.primary|=layout.slot==0;
            if(!std::strcmp(Py_TYPE(band.p)->tp_name,"_PlainBand")){
                if(PyList_Append(group.plain.p,band.p)<0)throw Error();
            }
            row_groups.push_back(group_index);
        }
        Ref signature=make_signature?Ref(PyList_AsTuple(signature_rows.p)):hold(old_signature.p);
        Ref merge_pairs=same_geometry?attr(gu,"_merge_pairs"):Ref(PyList_AsTuple(merge_rows.p));
        Ref schedule_values(PyList_New(0));
        for(ScheduleGroup& group:schedule_groups){
            Ref count=number(group.count);set(group.schedule.p,"count",count.p);
            set(group.schedule.p,"primary",group.primary?Py_True:Py_False);set(group.schedule.p,"plain",group.plain.p);
            if(PyList_Append(schedule_values.p,group.schedule.p)<0)throw Error();
        }
        Ref schedules(PyList_AsTuple(schedule_values.p));
        bool changed=!compare(signature.p,old_signature.p,Py_EQ);
        Ref active_revision=attr(gu,"_active_population_revision"),population_revision=attr(population.p,"revision");
        bool population_changed=!compare(active_revision.p,population_revision.p,Py_EQ);
        Ref consumed_values=attr(gu,"consumed"),unmet_values=attr(gu,"unmet");
        // Validate every cumulative integer before canonical assets are written.
        for(size_t index:consumed_order){PyObject* old=PyDict_GetItemWithError(consumed_values.p,cells[index].name.p);
            if(!old&&PyErr_Occurred())throw Error();if(old)sum(nonnegative(read_int(old)),cells[index].consumed);}
        for(size_t index:unmet_order){PyObject* old=PyDict_GetItemWithError(unmet_values.p,cells[index].name.p);
            if(!old&&PyErr_Occurred())throw Error();if(old)sum(nonnegative(read_int(old)),cells[index].unmet);}
        Ref one=number(1),revision=attr(gu,"state_revision"),next_revision=plus(revision.p,one.p),native_cache=hold(Py_None);
        I cache_revision;
        if(integer(next_revision.p,cache_revision)){
            Ref stamp=attr(gu,"_schedule_template_stamp");
            auto cache=std::make_unique<Cache>(cache_revision,std::move(stamp));
            cache->layouts.reserve(layouts.size());for(const Layout& layout:layouts)cache->layouts.emplace_back(layout);
            cache->cells.reserve(cells.size());for(const Cell& cell:cells)cache->cells.emplace_back(cell);
            cache->rows=result;
            for(size_t i=0;i<cache->rows.size();++i){cache->rows[i].origin=i;cache->rows[i].pristine=true;}
            Ref capsule(PyCapsule_New(cache.get(),cache_name,destroy_cache)),identities(PyList_AsTuple(rows.p));
            if(!capsule.p)throw Error();cache.release();native_cache=Ref(PyTuple_Pack(2,capsule.p,identities.p));
        }else if(PyErr_Occurred())throw Error();
        for(size_t i=0;i<result.size();++i)if(reused[i]){
            const Range& row=result[i];const Range& before=input[row.origin];
            PyObject* band=PyList_GET_ITEM(rows.p,static_cast<Py_ssize_t>(i));
            const ScheduleGroup& group=schedule_groups[row_groups[i]];
            bool materialize=reused[i]==2&&!cached_geometry;
            if(materialize)set(band,"_clock",Py_None);
            if(materialize||row.next!=before.next)put(band,"next_feed",group.next.p);
            if(materialize||row.dead!=before.dead)put(band,"dead",row.dead?Py_True:Py_False);
            if(materialize||row.hungry!=before.hungry||(row.hungry&&row.missed!=before.missed))
                put(band,"missed_since",group.missed.p);
        }
        // Structural shortages split ownership, but do not require copying the
        // same meal clock into every owner range on each subsequent meal.
        for(size_t i=0;i<result.size();++i){
            PyObject* band=PyList_GET_ITEM(rows.p,static_cast<Py_ssize_t>(i));
            if(!std::strcmp(Py_TYPE(band)->tp_name,"_Band"))
                set(band,"_clock",schedule_groups[row_groups[i]].schedule.p);
        }
        for(Cell& cell:cells){
            Ref stock=number(cell.stock);put(cell.entry.p,"amount",stock.p);
            if(weekly&&cell.pantry_present){Ref amount=number(cell.pantry);put_index(private_food.p,cell.name.p,amount.p);}
        }
        Ref wallet_value=money_object(wallet),coins_value=money_object(coins),target=number(day),lost_value=number(lost);
        set(population.p,"household_stones",wallet_value.p);set(market.p,"coins",coins_value.p);
        for(size_t index:consumed_order){Ref amount=number(cells[index].consumed);add_counter(consumed_values.p,cells[index].name.p,amount.p);}
        for(size_t index:unmet_order){Ref amount=number(cells[index].unmet);add_counter(unmet_values.p,cells[index].name.p,amount.p);}
        set(gu,"lost",lost_value.p);set(gu,"day",target.p);set(gu,"_shared_clocks",Py_True);
        set(gu,"bands",rows.p);set(gu,"primary",primary.p);set(gu,"starts",starts.p);set(gu,"_resident_slots",slots.p);
        if(changed){Ref before=attr(gu,"availability_revision"),after=plus(before.p,one.p);
            set(gu,"availability_revision",after.p);set(gu,"_availability_signature",signature.p);}
        set(gu,"state_revision",next_revision.p);
        Ref demand_cache=attr(gu,"_demand_cache");PyDict_Clear(demand_cache.p);set(gu,"_demand_profiles",Py_None);
        if(changed||population_changed){Ref active=attr(gu,"_active_cache");PyDict_Clear(active.p);set(gu,"_active_population_revision",population_revision.p);}
        set(gu,"_missing_cache",Py_None);set(gu,"_merge_pairs",merge_pairs.p);set(gu,"_schedules",schedules.p);
        set(gu,"_schedule_dirty",Py_False);set(gu,"_native_partial_cache",native_cache.p);
    }
};
static PyObject* run(PyObject* owner,I day){
    try{
        Kernel kernel(owner,day);
        {market_flow::NumericSection threads;kernel.calculate();}
        kernel.commit();Py_RETURN_NONE;
    }catch(const economy_packet::Unsupported&){Py_RETURN_NOTIMPLEMENTED;}
}
}
static PyObject* py_resident_gu_feed(PyObject*,PyObject* args){
    PyObject *owner,*day_value;if(!PyArg_ParseTuple(args,"OO",&owner,&day_value))return nullptr;
    I day;if(!integer(day_value,day)){if(PyErr_Occurred())return nullptr;Py_RETURN_NOTIMPLEMENTED;}
    try{return gu_feed::run(owner,day);}
    catch(const market_flow::Error&){return nullptr;}
    catch(const std::bad_alloc&){return PyErr_NoMemory();}
}
