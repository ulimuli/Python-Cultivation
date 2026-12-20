// Exact physical NPC claim transitions. The authoritative dictionaries remain
// visible to UI/save readers; ordering and finite-asset transfers are retained.
#pragma once
#include "mission_state.h"

namespace mission_dispatch {
using roster_kernel::Ref;

static PyObject* get(PyObject* mapping,const char* name) {
    return PyDict_GetItemString(mapping,name); // Borrowed; dictionaries stay alive.
}
static bool put(PyObject* mapping,const char* name,PyObject* value) {
    return value && PyDict_SetItemString(mapping,name,value) == 0;
}
static bool put_integer(PyObject* mapping,const char* name,I value) {
    Ref integer_object(PyLong_FromLongLong(value));
    return integer_object.value && put(mapping,name,integer_object.value);
}
static bool eq(PyObject* value,const char* text) {
    return value && PyUnicode_Check(value) && PyUnicode_CompareWithASCIIString(value,text) == 0;
}
static bool change_item(PyObject* mapping,PyObject* key,PyObject* amount,bool subtract=true) {
    Ref before(PyObject_GetItem(mapping,key));
    if (!before.value) return false;
    Ref after(subtract ? PyNumber_Subtract(before.value,amount) : PyNumber_Add(before.value,amount));
    return after.value && PyObject_SetItem(mapping,key,after.value) == 0;
}
static bool change_field(PyObject* mapping,const char* name,PyObject* amount,bool subtract=true) {
    PyObject* before=get(mapping,name);
    if (!before) return false;
    Ref after(subtract ? PyNumber_Subtract(before,amount) : PyNumber_Add(before,amount));
    return after.value && put(mapping,name,after.value);
}

static PyObject* claim(PyObject* args) {
    PyObject *hall,*key,*offer,*group,*day_object,*journey;
    if (!PyArg_ParseTuple(args,"OOOOOO",&hall,&key,&offer,&group,&day_object,&journey)) return nullptr;
    if (!PyDict_Check(offer) || !PyDict_Check(group)) return unsupported();
    I day,hours,deadline;
    PyObject *kind=get(offer,"kind"),*reward=get(offer,"reward"),*offer_hours=get(offer,"hours"),
        *offer_deadline=get(offer,"deadline"),*group_id=get(group,"id"),*group_kind=get(group,"kind"),
        *people=get(group,"members");
    if (!kind || !reward || !offer_hours || !offer_deadline || !group_id || !group_kind || !people)
        return unsupported();
    if (!integer(day_object,day) || !integer(offer_hours,hours) || !integer(offer_deadline,deadline) ||
        day < 0 || hours < 0) return PyErr_Occurred() ? nullptr : unsupported();
    Ref network(PyObject_GetAttrString(hall,"network"));
    Ref game(PyObject_GetAttrString(hall,"game"));
    if (!network.value || !game.value) return nullptr;
    Ref market(PyObject_CallMethod(network.value,"market","O",key));
    Ref teams(PyObject_GetAttrString(game.value,"teams"));
    if (!market.value || !teams.value) return nullptr;
    Ref villages(PyObject_GetAttrString(teams.value,"villages"));
    Ref population(PyObject_GetAttrString(market.value,"population"));
    Ref goods(PyObject_GetAttrString(market.value,"goods"));
    Ref stones(PyObject_GetAttrString(market.value,"primeval_stones"));
    if (!villages.value || !population.value || !goods.value || !stones.value) return nullptr;
    if (!PyDict_Check(villages.value) || !PyDict_Check(goods.value)) return unsupported();
    PyObject* village=PyDict_GetItemWithError(villages.value,key);
    if (!village || !PyDict_Check(village)) return PyErr_Occurred() ? nullptr : unsupported();
    const bool escort=eq(kind,"escort"), provisions=eq(kind,"provisions"), discovery=eq(kind,"discovery");
    if (!escort) {
        int expensive=PyObject_RichCompareBool(reward,stones.value,Py_GT);
        if (expensive<0) return nullptr;
        if (expensive) Py_RETURN_FALSE;
    }
    PyObject* raw_materials=get(offer,"materials");
    Ref materials(raw_materials ? Py_NewRef(raw_materials) : PyDict_New());
    if (!materials.value) return nullptr;
    if (!PyDict_Check(materials.value)) return unsupported();
    Py_ssize_t position=0; PyObject *name,*quantity;
    while (PyDict_Next(materials.value,&position,&name,&quantity)) {
        PyObject* entry=PyDict_GetItemWithError(goods.value,name);
        if (!entry || !PyDict_Check(entry)) return PyErr_Occurred() ? nullptr : unsupported();
        Ref reserve(PyObject_CallMethod(market.value,"reserve","O",name));
        if (!reserve.value) return nullptr;
        Ref required(PyNumber_Add(quantity,reserve.value));
        if (!required.value) return nullptr;
        int shortfall=PyObject_RichCompareBool(get(entry,"amount"),required.value,Py_LT);
        if (shortfall<0) return nullptr;
        if (shortfall) Py_RETURN_FALSE;
    }
    PyObject* raw_cargo=provisions ? get(offer,"quantity") : nullptr;
    Ref cargo(raw_cargo ? Py_NewRef(raw_cargo) : PyLong_FromLong(0));
    if (!cargo.value) return nullptr;
    int has_cargo=PyObject_IsTrue(cargo.value);
    if (has_cargo<0) return nullptr;
    PyObject* cargo_entry=nullptr;
    if (has_cargo) {
        PyObject* item=get(offer,"item");
        if (!item) return unsupported();
        cargo_entry=PyDict_GetItemWithError(goods.value,item);
        if (!cargo_entry || !PyDict_Check(cargo_entry)) return PyErr_Occurred() ? nullptr : unsupported();
        Ref reserve(PyObject_CallMethod(market.value,"reserve","O",item));
        if (!reserve.value) return nullptr;
        Ref required(PyNumber_Add(cargo.value,reserve.value));
        if (!required.value) return nullptr;
        int shortfall=PyObject_RichCompareBool(get(cargo_entry,"amount"),required.value,Py_LT);
        if (shortfall<0) return nullptr;
        if (shortfall) Py_RETURN_FALSE;
    }
    Ref gu(discovery ? PyObject_GetAttrString(game.value,"gu") : nullptr);
    Ref gu_state(discovery && gu.value ? PyObject_GetAttrString(gu.value,"state") : nullptr);
    PyObject *wild=nullptr,*definition=nullptr;
    if (discovery) {
        if (!gu.value || !gu_state.value) return nullptr;
        PyObject* markets=get(gu_state.value,"markets");
        PyObject* record=markets ? PyDict_GetItemWithError(markets,key) : nullptr;
        wild=record ? get(record,"wild") : nullptr; definition=get(offer,"gu_definition");
        if (!wild || !definition || !PyDict_Check(wild)) return unsupported();
        PyObject* count=PyDict_GetItemWithError(wild,definition);
        Ref one(PyLong_FromLong(1));
        if (!one.value) return nullptr;
        int shortfall=count ? PyObject_RichCompareBool(count,one.value,Py_LT) : 1;
        if (shortfall<0) return nullptr;
        if (shortfall) Py_RETURN_FALSE;
    }
    I finish,days=hours/24+(hours%24 != 0);
    if (!add(day,std::max<I>(1,days),finish)) return unsupported();
    I start_at=0,work_start=0,work_end=0,return_at=0;
    Ref shipments(escort ? PyObject_GetAttrString(network.value,"shipments") : nullptr);
    PyObject* shipment=nullptr;
    if (!escort) {
        Ref seed(PyObject_GetAttrString(population.value,"seed"));
        PyObject *ident=get(offer,"id"),*title=get(offer,"title");
        if (!seed.value || !ident || !title) return PyErr_Occurred() ? nullptr : unsupported();
        Ref text_seed(PyObject_Str(seed.value)),text_ident(PyObject_Str(ident));
        if (!text_seed.value || !text_ident.value) return nullptr;
        Ref travel(PyObject_CallFunctionObjArgs(journey,text_seed.value,text_ident.value,kind,title,nullptr));
        I seconds,work;
        if (!travel.value) return nullptr;
        if (!integer(travel.value,seconds) || !mul(day,86400,start_at) ||
            !add(start_at,seconds,work_start) || !mul(hours,3600,work) ||
            !add(work_start,work,work_end) || !add(work_end,seconds,return_at))
            return PyErr_Occurred() ? nullptr : unsupported();
        if (return_at > deadline) Py_RETURN_FALSE;
        finish=return_at/86400+(return_at%86400 != 0);
    } else {
        if (!shipments.value || !PyDict_Check(shipments.value)) return PyErr_Occurred() ? nullptr : unsupported();
        PyObject* shipment_id=get(offer,"shipment");
        if (!shipment_id) return unsupported();
        shipment=PyDict_GetItemWithError(shipments.value,shipment_id);
        if (!shipment) { if (PyErr_Occurred()) return nullptr; Py_RETURN_FALSE; }
        PyObject *escorted=get(shipment,"escort"),*npc=get(shipment,"npc_team"),*stage=get(shipment,"stage"),
            *fee=get(shipment,"fee"),*arrival=get(shipment,"arrival_day");
        if (!escorted || !stage || !fee || !arrival) return unsupported();
        int taken=PyObject_IsTrue(escorted),npc_taken=npc ? PyObject_IsTrue(npc) : 0;
        if (taken<0 || npc_taken<0) return nullptr;
        int poor=PyObject_RichCompareBool(fee,reward,Py_LT);
        if (poor<0) return nullptr;
        if (taken || npc_taken || !eq(stage,"Preparing") || poor) Py_RETURN_FALSE;
        if (!integer(arrival,finish)) return PyErr_Occurred() ? nullptr : unsupported();
    }
    I sequence,after_sequence,minimum_deadline,finish_deadline;
    if (!integer(get(village,"sequence"),sequence) || !add(sequence,1,after_sequence) ||
        !add(day,14,minimum_deadline) || !add(finish,3,finish_deadline))
        return PyErr_Occurred() ? nullptr : unsupported();
    Ref task(mission_state::create(offer,group,materials.value,reward,cargo.value,
        day,finish,std::max(minimum_deadline,finish_deadline),!escort,start_at,work_start,work_end,return_at));
    if (!task.value || task.value==Py_NotImplemented) return task.value ? unsupported() : nullptr;
    Ref ident(PyUnicode_FromFormat("%lld",static_cast<long long>(sequence)));
    PyObject* tasks=get(village,"tasks");
    if (!ident.value || !tasks || !PyDict_Check(tasks)) return PyErr_Occurred() ? nullptr : unsupported();
    // All fallback checks precede asset mutations. From here failures propagate
    // just as an allocation/callback failure in the ordered Python transition.
    if (escort) {
        if (!put(shipment,"npc_team",group_id) || !put_integer(shipment,"group_bonus",5) ||
            !change_field(shipment,"fee",reward)) return nullptr;
    } else {
        Ref remaining(PyNumber_Subtract(stones.value,reward));
        if (!remaining.value || PyObject_SetAttrString(market.value,"primeval_stones",remaining.value)<0) return nullptr;
    }
    position=0;
    while (PyDict_Next(materials.value,&position,&name,&quantity)) {
        PyObject* entry=PyDict_GetItemWithError(goods.value,name);
        if (!entry || !change_field(entry,"amount",quantity)) return nullptr;
    }
    if (has_cargo && !change_field(cargo_entry,"amount",cargo.value)) return nullptr;
    if (discovery) {
        Ref one(PyLong_FromLong(1));
        if (!one.value || !change_item(wild,definition,one.value)) return nullptr;
    }
    if (!put_integer(village,"sequence",after_sequence) || PyDict_SetItem(tasks,ident.value,task.value)<0) return nullptr;
    if (!escort) {
        Ref scheduled(PyObject_CallMethod(hall,"_schedule_local","OOO",key,ident.value,task.value));
        if (!scheduled.value) return nullptr;
    } else {
        Ref scheduled(PyObject_CallMethod(hall,"_schedule_legacy","OOO",key,ident.value,task.value));
        if (!scheduled.value) return nullptr;
    }
    Ref claimed(PyObject_CallMethod(hall,"claimed","O",offer));
    if (!claimed.value) return nullptr;
    Py_RETURN_TRUE;
}
}

static PyObject* py_mission_claim(PyObject*,PyObject* args) {
    try { return mission_dispatch::claim(args); }
    catch (const std::bad_alloc&) { return PyErr_NoMemory(); }
}
