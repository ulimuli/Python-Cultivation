// Exact intramonth settlement intervals. Daily meals and production run in a
// numeric loop; Python is entered only to capture/commit the bounded ledger.
#pragma once
namespace settlement_span {
using namespace economy_packet;
struct ShopGu {
    Ref ident;
    size_t cell;
    I count,clock,missed,interval,grace;
    bool hungry;
    ShopGu(Ref&& key):ident(std::move(key)){}
};
struct Span {
    Packet packet;
    PyObject* record;
    Ref stock,clocks,hunger,pantry;
    std::vector<ShopGu> worms;
    std::vector<I> held;
    Ref labor_capsule,payroll;
    span_labor::Plan* labor=nullptr;
    I farmland=0,earned=0,workdays=0;
    Span(PyObject* market,PyObject* pop,PyObject* residents,PyObject* shop,
         PyObject* indexed,PyObject* active,I target,PyObject* keepers=nullptr,PyObject* grouped=nullptr):packet(market,pop,residents,target,keepers,true),record(shop),
        stock(item(shop,"stock")),clocks(item(shop,"feeding_clock")),hunger(item(shop,"hungry_since")),pantry(item(shop,"pantry")){
        need(packet.weekly&&packet.duration>=1&&integer_item(shop,"last_day")==packet.gu_day);
        need(target<integer_item(shop,"next_emergence")&&target<integer_item(shop,"next_provision"));
        need(PyDict_Check(pantry.p)&&PyDict_Check(stock.p)&&PyDict_Check(clocks.p)&&PyDict_Check(hunger.p));
        Ref wallet=attr(pop,"household_stones");bool no_money=read_money(wallet.p)==0;
        for(auto& schedule:packet.schedules){
            if(schedule.dead)continue;
            if(schedule.hungry){
                // Contract households use only their private pantry. Savings
                // cannot conjure absent food; prove the pantry stays empty in
                // calculate() after each day's actual production/orders.
                need((packet.contracted||no_money)&&packet.cells[schedule.cell].pantry==0);continue;
            }
        }
        Ref ids(PySequence_Fast(active,"Active Gu identifiers must be a sequence"));
        if(!ids.p)throw Error();
        for(Py_ssize_t i=0;i<PySequence_Fast_GET_SIZE(ids.p);++i){
            PyObject* ident=PySequence_Fast_GET_ITEM(ids.p,i);
            Ref entry=indexed_value(indexed,ident);need(PyTuple_Check(entry.p)&&PyTuple_GET_SIZE(entry.p)==2);
            PyObject* definition=PyTuple_GET_ITEM(entry.p,0),*name=PyTuple_GET_ITEM(entry.p,1);
            Ref feeding=item(definition,"feeding");ShopGu row(hold(ident));row.cell=packet.cell(name);
            row.interval=product(nonnegative(integer_item(feeding.p,"interval_hours")),3600);
            row.grace=product(nonnegative(integer_item(feeding.p,"grace_hours")),3600);need(row.interval>0);
            Ref count=indexed_value(stock.p,ident),clock=indexed_value(clocks.p,ident),missed=indexed_value(hunger.p,ident);
            row.count=nonnegative(read_int(count.p));row.clock=read_int(clock.p);row.hungry=missed.p!=Py_None;
            row.missed=row.hungry?read_int(missed.p):0;
            need(row.clock<=product(packet.gu_day,86400));
            worms.push_back(std::move(row));
        }
        held.resize(packet.cells.size(),0);
        for(size_t i=0;i<packet.cells.size();++i){
            PyObject* value=PyDict_GetItemWithError(pantry.p,packet.cells[i].name.p);
            if(!value&&PyErr_Occurred())throw Error();held[i]=value?nonnegative(read_int(value)):0;
        }
        labor_capsule=span_labor::load(packet,grouped);
        if(labor_capsule.p!=Py_None){
            labor=static_cast<span_labor::Plan*>(PyCapsule_GetPointer(labor_capsule.p,span_labor::capsule_name));
            farmland=nonnegative(integer_attr(pop,"farmland"));payroll=attr(market,"payroll");
            earned=nonnegative(integer_item(payroll.p,"earned_units"));workdays=nonnegative(integer_item(payroll.p,"actual_workdays"));
            auto initial=labor->totals(packet.schedules,farmland);
            need(initial.harvest==packet.harvest);
            need(packet.normal_output==(sum(initial.harvest,packet.food)>=packet.total?initial.output:0));
            for(int r=0;r<3;++r)need(initial.keepers[r]==packet.keepers[r]);
        }
    }
    static Ref indexed_value(PyObject* mapping,PyObject* key){return Ref(PyObject_GetItem(mapping,key));}
    void calculate(){
        auto& p=packet;p.food_after=p.food;p.progress_after=p.old_progress;
        for(I elapsed=1;elapsed<=p.duration;++elapsed){
            bool labor_changed=false;
            if(labor){
                auto current=labor->totals(p.schedules,farmland);
                p.harvest=current.harvest;p.normal_output=current.output;
                for(int r=0;r<3;++r)p.keepers[r]=current.keepers[r];
                earned=sum(earned,current.units);workdays=sum(workdays,current.workers);
            }
            I now=product(sum(p.gu_day,elapsed),86400),before=p.food_after;
            I balance=sum(before,p.harvest-p.total),capacity=product(p.total,90);
            p.unfed_delta=sum(p.unfed_delta,balance<0?-balance:0);
            p.food_after=std::max<I>(0,std::min(capacity,balance));
            I exports=sum(std::max<I>(0,balance-capacity),elapsed==1?p.carry:0);
            p.output(p.food_cell,exports);
            bool fed=sum(p.harvest,before)>=p.total;
            I normal=fed?p.normal_output:0;
            if(p.normal_cell!=p.food_cell||normal==exports)p.output(p.normal_cell,normal);
            for(int r=1;r<=3;++r)if(fed&&p.keepers[r-1]){
                auto index=p.rank_cells[r-1];I count=product(p.keepers[r-1],12);p.output(index,count);
                p.cells[index].growth=sum(p.cells[index].growth,count);
            }
            p.progress_after=sum(p.progress_after,(fed&&p.keepers[p.rank-1])?1:0);
            I cycles=p.progress_after/p.period;p.progress_after%=p.period;
            if(p.rare_site){I count=product(cycles,p.site_units);p.output(p.special_cell,count);
                if(p.site_rank>=1&&p.site_rank<=3)p.cells[p.special_cell].growth=sum(p.cells[p.special_cell].growth,count);}
            p.fulfill_orders();
            // Schedules group owners sharing a meal clock; they are not the
            // resident-ID priority order. If a material can feed only part of
            // today's combined demand, the ordered range splitter must decide
            // which individual worms eat, even when one whole schedule fits.
            std::vector<I> needed(p.cells.size(),0);
            for(const auto& s:p.schedules)if(!s.dead_after&&s.next_after<=now){
                if(s.hungry_after){need(p.cells[s.cell].pantry==0);continue;}
                I meals=sum((now-s.next_after)/s.interval,1);
                needed[s.cell]=sum(needed[s.cell],product(product(meals,s.count),s.units));
            }
            for(size_t i=0;i<needed.size();++i)
                need(needed[i]<=p.cells[i].pantry||p.cells[i].pantry==0);
            for(auto& s:p.schedules)if(!s.dead_after&&s.next_after<=now){
                s.changed=true;
                if(s.hungry_after){
                    if(now>=sum(s.missed_after,s.grace)){
                        s.dead_after=true;s.hungry_after=false;p.lost_delta=sum(p.lost_delta,s.count);
                        p.availability_changed|=s.primary;p.missing_changed=true;
                    }else{
                        need(p.cells[s.cell].pantry==0);
                        s.consumed_key=true;s.unmet=sum(s.unmet,product(s.count,s.units));
                    }
                }else{
                    I meals=sum((now-s.next_after)/s.interval,1),count=product(product(meals,s.count),s.units);
                    auto& cell=p.cells[s.cell];s.consumed_key=true;
                    if(count<=cell.pantry){
                        cell.pantry-=count;cell.pantry_touched=true;
                        s.consumed=sum(s.consumed,count);s.next_after=sum(s.next_after,product(meals,s.interval));
                    }else{
                        // Empty private stores do not require a structural
                        // range split. Commit the maximal exact prefix through
                        // this meal, then recalculate labor before tomorrow.
                        // Partial rations retain the existing ID-priority path.
                        need(p.contracted&&cell.pantry==0);
                        s.hungry_after=true;s.missed_after=s.next_after;
                        s.unmet=sum(s.unmet,product(s.count,s.units));
                        if(now>=sum(s.missed_after,s.grace)){
                            s.dead_after=true;s.hungry_after=false;
                            p.lost_delta=sum(p.lost_delta,s.count);p.missing_changed=true;
                        }
                        labor_changed|=s.primary;p.availability_changed|=s.primary;
                    }
                }
            }
            for(auto& s:worms){
                I meals=std::max<I>(0,(now-s.clock)/s.interval);
                if(meals){
                    I count=product(s.count,meals);auto& cell=p.cells[s.cell];
                    if(!s.count||sum(held[s.cell],cell.amount)>=count){
                        I take=std::min(held[s.cell],count);held[s.cell]-=take;cell.amount-=count-take;s.hungry=false;
                    }else if(!s.hungry){s.hungry=true;s.missed=sum(s.clock,s.interval);}
                    s.clock=sum(s.clock,product(meals,s.interval));
                }
                if(s.hungry&&now>=sum(s.missed,s.grace)){s.count=0;s.hungry=false;}
            }
            if(labor_changed&&!labor){
                p.duration=elapsed;p.day=sum(p.gu_day,elapsed);p.now=now;
                break;
            }
        }
        // commit() uses funded only to select the availability invalidation.
        p.funded=!p.availability_changed&&!p.missing_changed;
    }
    void commit(){
        if(labor){
            Ref units=number(earned),days=number(workdays),last=number(packet.day);
            put(payroll.p,"earned_units",units.p);put(payroll.p,"actual_workdays",days.p);put(payroll.p,"last_accrual",last.p);
        }
        packet.commit(labor==nullptr);
        for(size_t i=0;i<packet.cells.size();++i){
            PyObject* old=PyDict_GetItemWithError(pantry.p,packet.cells[i].name.p);
            if(!old&&PyErr_Occurred())throw Error();
            if(old||held[i]){Ref value=number(held[i]);put_index(pantry.p,packet.cells[i].name.p,value.p);}
        }
        for(auto& s:worms){
            Ref count=number(s.count),clock=number(s.clock);
            put_index(stock.p,s.ident.p,count.p);put_index(clocks.p,s.ident.p,clock.p);
            if(s.hungry){Ref missed=number(s.missed);put_index(hunger.p,s.ident.p,missed.p);}
            else put_index(hunger.p,s.ident.p,Py_None);
        }
        Ref now=number(packet.now),day=number(packet.day);set(clocks.p,"now",now.p);put(record,"last_day",day.p);
    }
};
}
static PyObject* py_settlement_span(PyObject*,PyObject* args){
    PyObject *market,*population,*residents,*record,*indexed,*active,*target;int native_labor=0;
    if(!PyArg_ParseTuple(args,"OOOOOOO|p",&market,&population,&residents,&record,&indexed,&active,&target,&native_labor))return nullptr;
    I day;if(!integer(target,day)){if(PyErr_Occurred())return nullptr;Py_RETURN_NOTIMPLEMENTED;}
    try{
        market_flow::Ref inputs,keepers,grouped;
        if(residents==Py_None){
            economy_packet::need(economy_packet::ordinary_methods(population,"VillagePopulation",{"summary","working_jobs"}));
            market_flow::Ref owned=market_flow::attr(market,"resident_gu");
            economy_packet::need(economy_packet::ordinary_methods(owned.p,"ResidentGu",{"active_jobs","reconcile"}));
            market_flow::Ref first=market_flow::number(economy_packet::sum(economy_packet::integer_attr(population,"day"),1));
            inputs=population_flow::economic_inputs(population,first.p,keepers,native_labor?&grouped:nullptr);residents=inputs.p;
        }
        settlement_span::Span span(market,population,residents,record,indexed,active,day,keepers.p,grouped.p);
        {market_flow::NumericSection threads;span.calculate();}
        span.commit();Py_RETURN_NONE;
    }catch(const economy_packet::Unsupported&){Py_RETURN_NOTIMPLEMENTED;}
    catch(const market_flow::Error&){return nullptr;}
    catch(const std::bad_alloc&){return PyErr_NoMemory();}
}
