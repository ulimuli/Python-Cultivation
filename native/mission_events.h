// Resolve current packed mission records without creating editable task trees.
// Publicly edited records and academy encounters retain the Python resolver.
#pragma once
namespace mission_events {
using namespace market_flow;
using mission_state::Task;
using mission_state::Tree;
struct Unsupported {};
static void require(bool condition){if(!condition)throw Unsupported();}
static PyObject* scalar(const Tree& tree,const char* key){
    const Tree* field=tree.field(key);require(field&&field->kind==Tree::scalar);return field->value;
}
static PyObject* optional(const Tree& tree,const char* key,PyObject* fallback){
    const Tree* field=tree.field(key);require(!field||field->kind==Tree::scalar);return field?field->value:fallback;
}
static bool eq(PyObject* value,const char* name){return PyUnicode_Check(value)&&PyUnicode_CompareWithASCIIString(value,name)==0;}
static I bounded_integer(PyObject* value){I result;require(integer(value,result));return result;}
static Ref increment(PyObject* mapping,const char* key,PyObject* value){
    Ref before=item(mapping,key),after=plus(before.p,value);put(mapping,key,after.p);return after;
}
static void erase_if_present(PyObject* mapping,PyObject* key){
    int present=PyDict_Contains(mapping,key);if(present<0)throw Error();
    if(present&&PyDict_DelItem(mapping,key)<0)throw Error();
}
static void erase_field(PyObject* mapping,const char* name){
    if(PyDict_GetItemString(mapping,name)&&PyDict_DelItemString(mapping,name)<0)throw Error();
}
static bool standard_hall(PyObject* hall,PyObject* module){
    PyObject* cls=PyDict_GetItemString(module,"MissionHall");
    PyObject* expected=PyDict_GetItemString(module,"_STANDARD_EVENT_METHODS");
    if(!cls||reinterpret_cast<PyObject*>(Py_TYPE(hall))!=cls||!expected||!PyTuple_Check(expected)||PyTuple_GET_SIZE(expected)!=6)return false;
    Ref instance(PyObject_GenericGetDict(hall,nullptr));if(!instance.p)throw Error();
    const char* names[]={"_group_ready","effect","finished","claimed","state","_perform_local_work"};
    for(int i=0;i<6;++i){
        if(PyDict_GetItemString(instance.p,names[i])||
           PyDict_GetItemString(Py_TYPE(hall)->tp_dict,names[i])!=PyTuple_GET_ITEM(expected,i))return false;
    }
    return true;
}
struct Context {
    PyObject *hall,*key;Task& task;
    Ref game,network,teams,market,population,village,goods,geometry,slots;
    PyObject *kind,*offer_id;
    bool gu;
    I pop_day,required;
    group_kernel::BandKeys band_keys;
    Context(PyObject* h,PyObject* k,Task& t):hall(h),key(k),task(t),game(attr(h,"game")),
        network(attr(h,"network")),teams(attr(game.p,"teams")),market(call(attr(network.p,"market").p,{k})),
        population(attr(market.p,"population")),village(indexed(attr(teams.p,"villages").p,k)),goods(attr(market.p,"goods")) {
        require(economy_packet::ordinary_methods(network.p,"CaravanNetwork",{"security"}));
        PyObject* loaded=PyDict_GetItemString(PyImport_GetModuleDict(),"mission_hall");require(loaded&&PyModule_Check(loaded));
        PyObject* module=PyModule_GetDict(loaded);
        require(standard_hall(h,module));
        require(PyDict_GetItemString(module,"eligible")==PyDict_GetItemString(module,"_STANDARD_ELIGIBLE"));
        require(PyDict_Check(village.p)&&PyDict_Check(goods.p));
        kind=scalar(task.offer,"kind");offer_id=scalar(task.offer,"id");
        require(eq(task.kind,"Gu")||eq(task.kind,"Mortal"));gu=eq(task.kind,"Gu");
        require(compare(scalar(task.offer,"clan"),key,Py_EQ));
        required=bounded_integer(scalar(task.offer,"rank"));
        scalar(task.offer,"merit");
        if(eq(kind,"watch")||eq(kind,"patrol")||eq(kind,"repair"))optional(task.offer,"security_gain",Py_None);
        if(eq(kind,"discovery"))scalar(task.offer,"gu_definition");
        if(eq(kind,"escort"))scalar(task.offer,"shipment");
        require(task.materials.kind==Tree::dict);
        for(const auto& value:task.materials.children)require(value->kind==Tree::scalar);
        // Synchronize maintained demographic indexes before taking the capsule.
        call(attr(population.p,"_sync_demographics").p,{});
        Ref owned=attr(population.p,"gu");
        if(owned.p!=Py_None) {
            call(attr(owned.p,"reconcile").p,{});slots=attr(owned.p,"_resident_slots");
        }else slots=hold(Py_None);
        Ref packed=attr(population.p,"_native_roster_cohorts");
        require(PyTuple_Check(packed.p)&&PyTuple_GET_SIZE(packed.p)==2);
        geometry=hold(PyTuple_GET_ITEM(packed.p,1));
        require(PyCapsule_IsValid(geometry.p,roster_kernel::cohort_capsule));
        require(slots.p==Py_None||PyDict_Check(slots.p));
        pop_day=bounded_integer(attr(population.p,"day").p);
        if(!band_keys.valid())throw Error();
    }
    bool ready(){
        auto* rows=static_cast<std::vector<roster_kernel::Cohort>*>(PyCapsule_GetPointer(geometry.p,roster_kernel::cohort_capsule));
        size_t surviving=0;bool leader=false;I best_rank=0;
        for(size_t i=0;i<task.count;++i){
            I serial=task.members[i],age;
            if(serial<0)continue;
            size_t index=group_kernel::cohort_index(*rows,serial);if(index==rows->size())continue;
            const auto& cohort=(*rows)[index];I elapsed;
            require(roster_kernel::subtract(pop_day,cohort.born,elapsed));
            if(!group_kernel::eligible(cohort,pop_day,gu,age))continue;
            bool fed=true;
            if(gu&&!group_kernel::primary_ready(slots.p,serial,cohort.rank,fed,band_keys)){
                if(PyErr_Occurred())throw Error();throw Unsupported();
            }
            if(!fed)continue;
            ++surviving;best_rank=std::max(best_rank,cohort.rank);leader|=task.roles[i]==0;
        }
        return surviving>=3&&leader&&(!gu||best_rank>=required);
    }
    void allow_work(){
        // npc_patrol has one real, stateful academy exception. Keep its public
        // resolver and custom encounter implementations on the editable path.
        PyObject* combat=PyDict_GetItemString(PyImport_GetModuleDict(),"field_combat");
        Ref imported;
        if(!combat){imported=Ref(PyImport_ImportModule("field_combat"));combat=imported.p;}
        if(!combat)throw Error();
        require(PyModule_Check(combat));combat=PyModule_GetDict(combat);
        PyObject* original=PyDict_GetItemString(combat,"_STANDARD_NPC_PATROL");
        PyObject* reader=PyDict_GetItemString(combat,"_STANDARD_STATE");
        require(original&&reader&&PyDict_GetItemString(combat,"npc_patrol")==original&&PyDict_GetItemString(combat,"state")==reader);
        if(eq(kind,"patrol")){
            Ref academy=attr(game.p,"academy");require(PyDict_Check(academy.p));
            PyObject* journey=PyDict_GetItemString(academy.p,"journey");
            PyObject* home=PyDict_GetItemString(academy.p,"home");
            if(journey&&journey!=Py_None&&home&&compare(home,key,Py_EQ))throw Unsupported();
        }
    }
    void provisions(bool& success){
        if(!eq(kind,"provisions"))return;
        if(success){
            Ref total=attr(population.p,"total"),ninety=number(90),capacity=times(total.p,ninety.p),
                food=attr(population.p,"food"),room=minus(capacity.p,food.p),cargo=number(task.cargo);
            success=compare(room.p,cargo.p,Py_GE);
            if(success){Ref after=plus(food.p,cargo.p);set(population.p,"food",after.p);task.cargo=0;}
        }
    }
    void effect(I day){
        if(!eq(kind,"watch")&&!eq(kind,"patrol")&&!eq(kind,"repair"))return;
        Ref one=number(1),hundred=number(100);
        PyObject* gain=optional(task.offer,"security_gain",one.p);
        Ref security=item(village.p,"security"),raised=plus(security.p,gain),clipped=minimum(hundred.p,raised.p);
        put(village.p,"security",clipped.p);
        Ref routes=attr(network.p,"routes");PyObject* route=PyDict_GetItemWithError(routes.p,task.route);
        if(!route&&PyErr_Occurred())throw Error();
        if(route){
            Ref current=call(attr(network.p,"security").p,{route}),new_security=plus(current.p,gain),
                maximum=minimum(hundred.p,new_security.p),date=number(day);
            put(route,"security",maximum.p);put(route,"secured_day",date.p);
        }
    }
    void work(bool success){
        provisions(success);
        if(success)effect(task.work_end/86400);
        task.work_done=true;task.work_success=success;
    }
    Ref gu_shop(){
        Ref network_gu=attr(game.p,"gu"),state=attr(network_gu.p,"state"),markets=item(state.p,"markets");
        return indexed(markets.p,key);
    }
    void discovery(bool success,PyObject* at){
        if(!eq(kind,"discovery"))return;
        Ref shop=gu_shop();PyObject* id=scalar(task.offer,"gu_definition");
        Ref counts=item(shop.p,success?"stock":"wild"),before=indexed(counts.p,id),one=number(1);
        int stocked=PyObject_IsTrue(before.p);if(stocked<0)throw Error();
        if(success&&!stocked){
            Ref clocks=item(shop.p,"feeding_clock"),hunger=item(shop.p,"hungry_since");
            put_index(clocks.p,id,at);put_index(hunger.p,id,Py_None);
        }
        Ref after=plus(before.p,one.p);put_index(counts.p,id,after.p);
    }
    Ref shipment(){
        Ref shipments=attr(network.p,"shipments");PyObject* found=PyDict_GetItemWithError(shipments.p,scalar(task.offer,"shipment"));
        if(!found&&PyErr_Occurred())throw Error();return hold(found?found:Py_None);
    }
    void finish(PyObject* ident,I day,PyObject* at,bool success){
        Ref one=number(1),zero=number(0);
        if(eq(kind,"escort")){
            Ref convoy=shipment();
            if(success){
                success=convoy.p!=Py_None;
                if(success){
                    Ref lost=item(convoy.p,"lost"),original=item(convoy.p,"original"),stage=item(convoy.p,"stage");
                    success=compare(lost.p,original.p,Py_LT)&&(eq(stage.p,"Returning")||eq(stage.p,"Unloading"));
                }
            }
            if(convoy.p!=Py_None){erase_field(convoy.p,"npc_team");erase_field(convoy.p,"group_bonus");}
        }
        discovery(success,at);
        if(success){
            Ref payroll=attr(market.p,"payroll");
            if(payroll.p!=Py_None){Ref before=item(payroll.p,"bonus_escrow"),after=plus(before.p,task.escrow);put(payroll.p,"bonus_escrow",after.p);}
            else{Ref wallet=attr(population.p,"household_stones"),paid=plus(wallet.p,task.escrow);set(population.p,"household_stones",paid.p);}
            increment(village.p,"completed",one.p);
            if(!task.physical)effect(day);
        }else{
            Ref convoy=eq(kind,"escort")?shipment():hold(Py_None);
            if(convoy.p!=Py_None)increment(convoy.p,"fee",task.escrow);
            else{Ref wallet=attr(market.p,"primeval_stones"),refund=plus(wallet.p,task.escrow);set(market.p,"primeval_stones",refund.p);}
            increment(village.p,"failed",one.p);
            if(!task.physical||!task.work_success){
                for(size_t i=0;i<task.materials.keys.size();++i){
                    Ref entry=indexed(goods.p,task.materials.keys[i]),amount=item(entry.p,"amount"),
                        refunded=plus(amount.p,task.materials.children[i]->value),capacity=attr(market.p,"capacity"),
                        clipped=minimum(capacity.p,refunded.p);put(entry.p,"amount",clipped.p);
                }
            }
            if(task.cargo){
                Ref food_name(PyUnicode_FromString("Normal Common Food path materials")),entry=indexed(goods.p,food_name.p),
                    amount=item(entry.p,"amount"),cargo=number(task.cargo),refunded=plus(amount.p,cargo.p),
                    capacity=attr(market.p,"capacity"),clipped=minimum(capacity.p,refunded.p);put(entry.p,"amount",clipped.p);
            }
        }
        PyObject* merit=scalar(task.offer,"merit");
        call(attr(teams.p,"record_result").p,{key,task.group,success?Py_True:Py_False,success?task.escrow:zero.p,success?merit:zero.p});
        Ref members(mission_state::field(task,3)),date=number(day),history=item(village.p,"history"),
            row(Py_BuildValue("{s:O,s:O,s:O,s:O,s:s,s:O}","day",date.p,"group",task.group,"job",task.job,
                "members",members.p,"result",success?"Completed":"Failed","paid",success?task.escrow:zero.p));
        if(task.physical){
            Ref start=number(task.start_at),returned=number(task.return_at);
            put(row.p,"local_mission_version",one.p);put(row.p,"start_at",start.p);put(row.p,"return_at",returned.p);
        }
        if(PyList_Append(history.p,row.p)<0)throw Error();
        Py_ssize_t size=PyList_GET_SIZE(history.p);Ref recent(PyList_GetSlice(history.p,std::max<Py_ssize_t>(0,size-20),size));
        put(village.p,"history",recent.p);
        Ref tasks=item(village.p,"tasks");if(PyDict_DelItem(tasks.p,ident)<0)throw Error();
        Ref board=call(attr(hall,"state").p,{key}),offers=item(board.p,"offers"),cooldowns=item(board.p,"cooldowns"),
            until=number(day+(success?3:1));
        erase_if_present(offers.p,offer_id);put_index(cooldowns.p,offer_id,until.p);
    }
};
static PyObject* work(PyObject* args){
    PyObject *hall,*key,*record;if(!PyArg_ParseTuple(args,"OOO",&hall,&key,&record))return nullptr;
    Task* task=mission_state::packed(record);require(task&&task->physical);
    if(task->work_done)Py_RETURN_NONE;
    Context context(hall,key,*task);context.allow_work();bool success=context.ready();context.work(success);Py_RETURN_NONE;
}
static PyObject* finish(PyObject* args){
    PyObject *hall,*key,*ident,*record,*day_object,*at_object;
    if(!PyArg_ParseTuple(args,"OOOOOO",&hall,&key,&ident,&record,&day_object,&at_object))return nullptr;
    Task* task=mission_state::packed(record);require(task);
    I day=bounded_integer(day_object),at,unused;require(day>=0&&add(day,3,unused));
    Ref at_value;
    if(at_object==Py_None){require(mul(day,86400,at));at_value=number(at);}else{at=bounded_integer(at_object);at_value=hold(at_object);}
    if(task->physical&&at<task->return_at)Py_RETURN_FALSE;
    Context context(hall,key,*task);
    // All shape/extension exits precede any work or asset changes.
    scalar(task->offer,"merit");
    bool success;
    if(task->physical){
        if(!task->work_done){context.allow_work();bool ready=context.ready();context.work(ready);}
        success=task->work_success&&context.ready();
    }else{success=context.ready();context.provisions(success);}
    context.finish(ident,day,at_value.p,success);Py_RETURN_TRUE;
}
}
static PyObject* py_mission_work(PyObject*,PyObject* args){
    try{return mission_events::work(args);}
    catch(const mission_events::Unsupported&){Py_RETURN_NOTIMPLEMENTED;}
    catch(const market_flow::Error&){return nullptr;}
    catch(const std::bad_alloc&){return PyErr_NoMemory();}
}
static PyObject* py_mission_finish(PyObject*,PyObject* args){
    try{return mission_events::finish(args);}
    catch(const mission_events::Unsupported&){Py_RETURN_NOTIMPLEMENTED;}
    catch(const market_flow::Error&){return nullptr;}
    catch(const std::bad_alloc&){return PyErr_NoMemory();}
}
