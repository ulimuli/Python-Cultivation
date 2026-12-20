// Full non-watch board generation. All scalar/range inputs are validated
// before records are replaced; finite assets are only read by this operation.
#pragma once
#include <string>

namespace mission_refresh {
using roster_kernel::Ref;
using mission_dispatch::get;
using mission_dispatch::put;
using mission_dispatch::eq;
static bool set_i(PyObject* target,const char* key,I value) {
    return mission_dispatch::put_integer(target,key,value);
}
static PyObject* text(const std::string& value) { return PyUnicode_FromStringAndSize(value.data(),value.size()); }
static std::string commas(I value) {
    std::string result=std::to_string(value);
    for (size_t at=result.size();at>3;) { at-=3; result.insert(at,","); }
    return result;
}

struct Poster {
    PyObject *offers,*templates,*previous,*occupied,*cooldowns,*key,*coord,*clan,*stones,*day,*offer_type;
    I date;
    bool post(PyObject* token,PyObject* kind,PyObject* title,PyObject* reason,PyObject* reward,I merit,
              PyObject* role,PyObject* host,I hours,I rank,I deadline_days,PyObject* fields) {
        Ref separator(PyUnicode_FromString("|hall|"));
        Ref base(separator.value ? PyUnicode_Concat(key,separator.value) : nullptr);
        Ref ident(base.value ? PyUnicode_Concat(base.value,token) : nullptr);
        if (!ident.value) return false;
        int claimed=PySet_Contains(occupied,ident.value);
        PyObject* until=PyDict_GetItemWithError(cooldowns,ident.value);
        int cooling=until ? PyObject_RichCompareBool(until,day,Py_GT) : 0;
        if (claimed<0 || cooling<0) return false;
        if (claimed || cooling || host==Py_None) return true;
        if (!eq(kind,"escort")) {
            int expensive=PyObject_RichCompareBool(reward,stones,Py_GT);
            if (expensive<0) return false;
            if (expensive) return true;
        }
        Ref merit_object(PyLong_FromLongLong(merit)),hours_object(PyLong_FromLongLong(hours)),
            rank_object(PyLong_FromLongLong(rank)),deadline_object(PyLong_FromLongLong(deadline_days));
        if (!merit_object.value || !hours_object.value || !rank_object.value || !deadline_object.value) return false;
        Ref signature(PyTuple_Pack(13,kind,title,reason,reward,merit_object.value,role,hours_object.value,
            rank_object.value,deadline_object.value,fields,host,coord,clan));
        if (!signature.value) return false;
        PyObject* cached=eq(kind,"escort") ? nullptr : PyDict_GetItemWithError(templates,token);
        PyObject* old=PyDict_GetItemWithError(previous,ident.value);
        if (cached && PyTuple_Check(cached) && PyTuple_GET_SIZE(cached)==3) {
            PyObject* offer=PyTuple_GET_ITEM(cached,1);
            if (old==offer && PyDict_Check(offer)) {
                int same=PyObject_RichCompareBool(PyTuple_GET_ITEM(cached,0),signature.value,Py_EQ);
                if (same<0) return false;
                if (same) {
                    Ref revision(PyObject_GetAttrString(offer,"revision"));
                    if (!revision.value) return false;
                    same=PyObject_RichCompareBool(revision.value,PyTuple_GET_ITEM(cached,2),Py_EQ);
                    if (same<0) return false;
                    PyObject* old_coord=get(offer,"coord");
                    if (same && old_coord) {
                        Ref tuple(PySequence_Tuple(old_coord));
                        if (!tuple.value) return false;
                        same=PyObject_RichCompareBool(tuple.value,coord,Py_EQ);
                        if (same<0) return false;
                        if (same) return PyDict_SetItem(offers,ident.value,offer)==0;
                    }
                }
            }
        }
        I deadline;
        if (!add(date,deadline_days,deadline) || !mul(deadline,86400,deadline)) {
            PyErr_SetString(PyExc_OverflowError,"Mission date exceeds native bounds."); return false;
        }
        Ref description(PyDict_New()),coord_list(PySequence_List(coord)),status(PyUnicode_FromString("Available"));
        if (!description.value || !coord_list.value || !status.value) return false;
        if (!put(description.value,"id",ident.value) || !put(description.value,"clan",key) ||
            !put(description.value,"coord",coord_list.value) || !put(description.value,"clan_name",clan) ||
            !put(description.value,"kind",kind) || !put(description.value,"title",title) ||
            !put(description.value,"reason",reason) || !put(description.value,"reward",reward) ||
            !put(description.value,"merit",merit_object.value) || !put(description.value,"issuer",host) ||
            !put(description.value,"role",role) || !put(description.value,"rank",rank_object.value) ||
            !put(description.value,"duration",hours_object.value) || !put(description.value,"hours",hours_object.value) ||
            !put(description.value,"member",eq(kind,"provisions") ? Py_False : Py_True) ||
            !set_i(description.value,"deadline",deadline) || !put(description.value,"status",status.value) ||
            !put(description.value,"hall",Py_True) || PyDict_Update(description.value,fields)<0) return false;
        if (old && !put(description.value,"deadline",get(old,"deadline"))) return false;
        Ref offer(PyObject_CallFunctionObjArgs(offer_type,description.value,nullptr));
        if (!offer.value) return false;
        // The Python reference performs this assignment after construction;
        // keep its mutation revision as well as its visible deadline.
        Ref deadline_key(PyUnicode_FromString("deadline"));
        if (!deadline_key.value || PyObject_SetItem(offer.value,deadline_key.value,get(description.value,"deadline"))<0 ||
            PyDict_SetItem(offers,ident.value,offer.value)<0) return false;
        if (!eq(kind,"escort")) {
            Ref revision(PyObject_GetAttrString(offer.value,"revision"));
            Ref cache(revision.value ? PyTuple_Pack(3,signature.value,offer.value,revision.value) : nullptr);
            if (!cache.value || PyDict_SetItem(templates,token,cache.value)<0) return false;
            while (PyDict_Size(templates)>128) {
                Py_ssize_t position=0; PyObject *first,*value;
                if (!PyDict_Next(templates,&position,&first,&value) || PyDict_DelItem(templates,first)<0) return false;
            }
        }
        return true;
    }
};

static PyObject* refresh(PyObject* args) {
    PyObject *offers,*templates,*previous,*occupied,*cooldowns,*key,*coord,*clan,*stones,*day_object,
        *offer_type,*guard,*treasurer,*merchant,*route_data,*goods,*repairs,*food_name,*food_object,
        *total_object,*incoming_object,*reserves,*wild_ids,*worms,*shipments,*routes;
    if (!PyArg_ParseTuple(args,"OOOOOOOOOOOOOOOOOOOOOOOOOO",&offers,&templates,&previous,&occupied,&cooldowns,
        &key,&coord,&clan,&stones,&day_object,&offer_type,&guard,&treasurer,&merchant,&route_data,&goods,
        &repairs,&food_name,&food_object,&total_object,&incoming_object,&reserves,&wild_ids,&worms,&shipments,&routes)) return nullptr;
    if (!PyDict_Check(offers) || !PyDict_Check(templates) || !PyDict_Check(previous) || !PyAnySet_Check(occupied) ||
        !PyDict_Check(cooldowns) || !PyDict_Check(goods) || !PyDict_Check(reserves) || !PyDict_Check(worms) ||
        !PyDict_Check(routes) || !PyUnicode_Check(key) || !PyTuple_Check(coord) || !PyUnicode_Check(clan) ||
        !PyList_Check(route_data) || !PyTuple_Check(repairs) || !PyList_Check(wild_ids) || !PyList_Check(shipments)) return unsupported();
    I day,food,total,incoming,maximum_date,total_need;
    if (!integer(day_object,day) || !integer(food_object,food) || !integer(total_object,total) ||
        !integer(incoming_object,incoming) || day<0 || food<0 || total<0 || incoming<0 ||
        food>9007199254740992LL || total>9007199254740992LL ||
        !add(day,400000000,maximum_date) || !mul(maximum_date,86400,maximum_date) ||
        !mul(total,60,total_need) || !roster_kernel::subtract(total_need,food,total_need) ||
        !roster_kernel::subtract(total_need,incoming,total_need)) return PyErr_Occurred() ? nullptr : unsupported();
    // Validate all shapes and numeric fields before the first generated record.
    for (Py_ssize_t i=0;i<PyList_GET_SIZE(route_data);++i) {
        PyObject* entry=PyList_GET_ITEM(route_data,i); I danger,security;
        if (!PyTuple_Check(entry) || PyTuple_GET_SIZE(entry)!=3 || !PyDict_Check(PyTuple_GET_ITEM(entry,0)) ||
            !PyLong_CheckExact(PyTuple_GET_ITEM(entry,1)) || !PyLong_CheckExact(PyTuple_GET_ITEM(entry,2)) ||
            !integer(PyTuple_GET_ITEM(entry,1),danger) || !integer(PyTuple_GET_ITEM(entry,2),security)) return unsupported();
        PyObject* route=PyTuple_GET_ITEM(entry,0);
        if (!get(route,"id") || !get(route,"a") || !get(route,"b") ||
            !PyUnicode_Check(get(route,"id")) || !PyUnicode_Check(get(route,"a")) || !PyUnicode_Check(get(route,"b"))) return unsupported();
    }
    for (Py_ssize_t i=0;i<PyTuple_GET_SIZE(repairs);++i) {
        PyObject* entry=PyTuple_GET_ITEM(repairs,i); I amount,stock,reserve; double price;
        if (!PyTuple_Check(entry) || PyTuple_GET_SIZE(entry)!=3 || !integer(PyTuple_GET_ITEM(entry,1),amount) || amount<0) return unsupported();
        PyObject* name=PyTuple_GET_ITEM(entry,0); PyObject* good=PyDict_GetItemWithError(goods,name);
        PyObject* reserved=PyDict_GetItemWithError(reserves,name);
        if (!good || !reserved || !PyDict_Check(good) || !get(good,"amount") || !get(good,"value") ||
            !integer(get(good,"amount"),stock) || !integer(reserved,reserve) ||
            !(PyFloat_CheckExact(get(good,"value")) || PyLong_CheckExact(get(good,"value")))) return unsupported();
        price=PyFloat_AsDouble(get(good,"value"));
        if (PyErr_Occurred()) return nullptr;
        if (!std::isfinite(price) || price<0 || price>1e12 || !add(amount,reserve,stock)) return unsupported();
    }
    PyObject* food_entry=PyDict_GetItemWithError(goods,food_name); PyObject* food_reserve=PyDict_GetItemWithError(reserves,food_name);
    I food_stock,reserved_food,available;
    if (!food_entry || !PyDict_Check(food_entry) || !get(food_entry,"amount") || !get(food_entry,"value") || !food_reserve ||
        !(PyFloat_CheckExact(get(food_entry,"value")) || PyLong_CheckExact(get(food_entry,"value"))) ||
        !integer(get(food_entry,"amount"),food_stock) || !integer(food_reserve,reserved_food) ||
        !roster_kernel::subtract(food_stock,reserved_food,available)) return unsupported();
    double food_price=PyFloat_AsDouble(get(food_entry,"value"));
    if (PyErr_Occurred()) return nullptr;
    if (!std::isfinite(food_price) || food_price<0 || food_price>1e12) return unsupported();
    for (Py_ssize_t i=0;i<PyList_GET_SIZE(wild_ids);++i) {
        PyObject* spec=PyDict_GetItemWithError(worms,PyList_GET_ITEM(wild_ids,i)); I rank;
        if (!spec || !PyDict_Check(spec) || !get(spec,"name") || !get(spec,"rarity") || !get(spec,"path") ||
            !get(spec,"rank") || !PyLong_CheckExact(get(spec,"rank")) ||
            !PyUnicode_Check(PyList_GET_ITEM(wild_ids,i)) || !PyUnicode_Check(get(spec,"name")) ||
            !PyUnicode_Check(get(spec,"rarity")) || !PyUnicode_Check(get(spec,"path")) ||
            !integer(get(spec,"rank"),rank) || rank<0 || rank>1000) return unsupported();
    }
    for (Py_ssize_t i=0;i<PyList_GET_SIZE(shipments);++i) {
        PyObject* s=PyList_GET_ITEM(shipments,i); I days,arrival;
        if (!PyDict_Check(s) || !get(s,"source") || !get(s,"stage") || !get(s,"escort") || !get(s,"fee") ||
            !get(s,"escort_pay") || !get(s,"arrival_day") || !integer(get(s,"arrival_day"),arrival) ||
            arrival<0 || arrival>day+400000000 || !get(s,"id") || !get(s,"target") || !get(s,"route")) return unsupported();
        PyObject* route=PyDict_GetItemWithError(routes,get(s,"route"));
        if (!route || !get(route,"days") || !integer(get(route,"days"),days) || days<0 || days>1000000) return unsupported();
    }
    Poster p{offers,templates,previous,occupied,cooldowns,key,coord,clan,stones,day_object,offer_type,day};
    Ref patrol(PyUnicode_FromString("patrol")),repair(PyUnicode_FromString("repair")),provisions(PyUnicode_FromString("provisions")),
        discovery(PyUnicode_FromString("discovery")),escort(PyUnicode_FromString("escort")),
        guard_role(PyUnicode_FromString("Guard captain")),treasury_role(PyUnicode_FromString("Treasury steward")),
        merchant_role(PyUnicode_FromString("Caravan merchant"));
    if (!patrol.value || !repair.value || !provisions.value || !discovery.value || !escort.value ||
        !guard_role.value || !treasury_role.value || !merchant_role.value) return nullptr;
    for (Py_ssize_t i=0;i<PyList_GET_SIZE(route_data);++i) {
        PyObject* entry=PyList_GET_ITEM(route_data,i); PyObject* route=PyTuple_GET_ITEM(entry,0);
        I danger,security;
        integer(PyTuple_GET_ITEM(entry,1),danger); integer(PyTuple_GET_ITEM(entry,2),security);
        int same=PyObject_RichCompareBool(get(route,"a"),key,Py_EQ);
        if (same<0) return nullptr;
        PyObject* target=get(route,same ? "b" : "a");
        Ref reason(PyUnicode_FromFormat("Route to %U; danger %lld%%, security %lld/100.",target,
            static_cast<long long>(danger),static_cast<long long>(security)));
        if (!reason.value) return nullptr;
        for (I sector=0;sector<3;++sector) {
            I rank=danger>=30 && sector==2 ? 2 : 1;
            Ref token(PyUnicode_FromFormat("patrol:%U:%lld",get(route,"id"),static_cast<long long>(sector)));
            Ref title(PyUnicode_FromFormat("Trail patrol: sector %lld",static_cast<long long>(sector+1)));
            Ref reward(PyLong_FromLong(rank==1 ? 12 : 20));
            Ref fields(Py_BuildValue("{s:O,s:i}","route",get(route,"id"),"security_gain",rank==1 ? 8 : 12));
            if (!token.value || !title.value || !reward.value || !fields.value ||
                !p.post(token.value,patrol.value,title.value,reason.value,reward.value,rank==1 ? 8 : 12,
                    guard_role.value,guard,rank==1 ? 16 : 24,rank,14,fields.value)) return nullptr;
        }
    }
    for (Py_ssize_t i=0;i<PyTuple_GET_SIZE(repairs);++i) {
        PyObject* entry=PyTuple_GET_ITEM(repairs,i); PyObject* name=PyTuple_GET_ITEM(entry,0); I amount,stock,reserve;
        integer(PyTuple_GET_ITEM(entry,1),amount);
        PyObject* good=PyDict_GetItemWithError(goods,name);
        integer(get(good,"amount"),stock); integer(PyDict_GetItemWithError(reserves,name),reserve);
        if (stock<amount+reserve) continue;
        double price=PyFloat_AsDouble(get(good,"value"));
        Ref token(PyUnicode_FromFormat("repair:%zd",i));
        Ref title(PyUnicode_FromFormat("Repair %U",PyTuple_GET_ITEM(entry,2)));
        Ref reason(PyUnicode_FromFormat("Consume %lld %U for clan buildings. Materials cannot be used twice.",
            static_cast<long long>(amount),name));
        Ref reward(PyLong_FromDouble(std::ceil(amount*price)+4));
        Ref materials(PyDict_New()),fields(PyDict_New()),quantity(PyLong_FromLongLong(amount));
        if (!token.value || !title.value || !reason.value || !reward.value || !materials.value || !fields.value ||
            !quantity.value || PyDict_SetItem(materials.value,name,quantity.value)<0 ||
            !put(fields.value,"materials",materials.value) || !put(fields.value,"route",Py_None) ||
            !p.post(token.value,repair.value,title.value,reason.value,reward.value,3,treasury_role.value,treasurer,8,0,14,fields.value)) return nullptr;
    }
    I remaining=std::min(std::max<I>(0,available),std::max<I>(0,total_need));
    for (I lot=0;lot<6 && remaining;++lot) {
        I amount=std::min<I>(3000,remaining); remaining-=amount;
        Ref token(PyUnicode_FromFormat("granary:%lld",static_cast<long long>(lot)));
        Ref title(PyUnicode_FromFormat("Granary ration delivery %lld",static_cast<long long>(lot+1)));
        Ref quantity_text(text(commas(amount)));
        Ref ratio(PyFloat_FromDouble(static_cast<double>(food)/std::max<I>(1,total)));
        Ref format(PyUnicode_FromString(".1f"));
        Ref formatted(ratio.value && format.value ? PyObject_Format(ratio.value,format.value) : nullptr);
        Ref reason(formatted.value && quantity_text.value ? PyUnicode_FromFormat(
            "Move %U rations into the clan granary; reserve %U days.",quantity_text.value,formatted.value) : nullptr);
        Ref reward(PyLong_FromDouble(std::ceil(amount*food_price)+4));
        Ref fields(Py_BuildValue("{s:O,s:L,s:O}","item",food_name,"quantity",static_cast<long long>(amount),"route",Py_None));
        if (!token.value || !title.value || !reason.value || !reward.value || !fields.value ||
            !p.post(token.value,provisions.value,title.value,reason.value,reward.value,4,treasury_role.value,treasurer,8,0,14,fields.value)) return nullptr;
    }
    for (Py_ssize_t i=0;i<PyList_GET_SIZE(wild_ids);++i) {
        PyObject* id=PyList_GET_ITEM(wild_ids,i); PyObject* spec=PyDict_GetItemWithError(worms,id); I rank;
        integer(get(spec,"rank"),rank);
        Ref token(PyUnicode_FromFormat("discovery:%U",id)),title(PyUnicode_FromFormat("Find %U",get(spec,"name")));
        Ref reason(PyUnicode_FromFormat("Search local Rank %lld %U %U habitats. A wild specimen is reported; capture it unrefined.",
            static_cast<long long>(rank),get(spec,"rarity"),get(spec,"path")));
        Ref reward(PyLong_FromLongLong(rank*4));
        Ref fields(Py_BuildValue("{s:O,s:O}","gu_definition",id,"route",Py_None));
        if (!token.value || !title.value || !reason.value || !reward.value || !fields.value ||
            !p.post(token.value,discovery.value,title.value,reason.value,reward.value,6,guard_role.value,guard,8*rank,rank,14,fields.value)) return nullptr;
    }
    for (Py_ssize_t i=0;i<PyList_GET_SIZE(shipments);++i) {
        PyObject* s=PyList_GET_ITEM(shipments,i); int home=PyObject_RichCompareBool(get(s,"source"),key,Py_EQ);
        if (home<0) return nullptr;
        if (!home || !eq(get(s,"stage"),"Preparing")) continue;
        int escorted=PyObject_IsTrue(get(s,"escort"));
        PyObject* crew=get(s,"npc_team"); int assigned=crew ? PyObject_IsTrue(crew) : 0;
        int poor=PyObject_RichCompareBool(get(s,"fee"),get(s,"escort_pay"),Py_LT);
        if (escorted<0 || assigned<0 || poor<0) return nullptr;
        if (escorted || assigned || poor) continue;
        I days,arrival;
        PyObject* route=PyDict_GetItemWithError(routes,get(s,"route"));
        integer(get(route,"days"),days); integer(get(s,"arrival_day"),arrival);
        Ref token(PyUnicode_FromFormat("escort:%U",get(s,"id"))),title(PyUnicode_FromFormat("Escort caravan %U",get(s,"id")));
        Ref reason(PyUnicode_FromFormat("Guard a real convoy to %U. Return when it reaches its trading stop.",get(s,"target")));
        Ref fields(Py_BuildValue("{s:O,s:O}","shipment",get(s,"id"),"route",get(s,"route")));
        if (!token.value || !title.value || !reason.value || !fields.value ||
            !p.post(token.value,escort.value,title.value,reason.value,get(s,"escort_pay"),12,merchant_role.value,merchant,
                (days+1)*24,2,std::max<I>(14,arrival+3-day),fields.value)) return nullptr;
    }
    Py_RETURN_TRUE;
}
}

static PyObject* py_mission_refresh(PyObject*,PyObject* args) {
    try { return mission_refresh::refresh(args); }
    catch (const std::bad_alloc&) { return PyErr_NoMemory(); }
}
