// Batch the fixed watch-board slots; actual notices remain editable _Offer
// dictionaries with stable deadlines and ordinary canonical snapshots.
#pragma once

namespace mission_watch {
using roster_kernel::Ref;
using mission_dispatch::put;
using mission_dispatch::get;

static bool same(PyObject* left,PyObject* right) {
    return left == right || PyObject_RichCompareBool(left,right,Py_EQ) == 1;
}

static PyObject* post(PyObject* args) {
    PyObject *offers,*templates,*previous,*occupied,*cooldowns,*key,*coord,*clan,*host,*stones,
        *routes,*day_object,*specs,*offer_type,*reason,*role;
    if (!PyArg_ParseTuple(args,"OOOOOOOOOOOOOOOO",&offers,&templates,&previous,&occupied,&cooldowns,
                         &key,&coord,&clan,&host,&stones,&routes,&day_object,&specs,&offer_type,&reason,&role)) return nullptr;
    if (!PyDict_Check(offers) || !PyDict_Check(templates) || !PyDict_Check(previous) ||
        !PyAnySet_Check(occupied) || !PyDict_Check(cooldowns) || !PyUnicode_Check(key) ||
        !PyTuple_Check(coord) || !PyList_Check(routes) || !PyTuple_Check(specs)) return unsupported();
    I day,deadline;
    if (!integer(day_object,day) || !add(day,14,deadline) || !mul(deadline,86400,deadline))
        return PyErr_Occurred() ? nullptr : unsupported();
    for (Py_ssize_t i=0;i<PyTuple_GET_SIZE(specs);++i) {
        PyObject* spec=PyTuple_GET_ITEM(specs,i); I shift;
        if (!PyTuple_Check(spec) || PyTuple_GET_SIZE(spec) != 7 ||
            !integer(PyTuple_GET_ITEM(spec,6),shift) || shift<0) return PyErr_Occurred() ? nullptr : unsupported();
    }
    if (host == Py_None) Py_RETURN_TRUE;
    Ref prefix(PyUnicode_FromString("|hall|"));
    if (!prefix.value) return nullptr;
    Ref base(PyUnicode_Concat(key,prefix.value));
    Ref watch(PyUnicode_FromString("watch")),status(PyUnicode_FromString("Available")),
        hours(PyLong_FromLong(8)),default_deadline(PyLong_FromLongLong(deadline)),
        deadline_key(PyUnicode_FromString("deadline"));
    if (!prefix.value || !base.value || !watch.value || !status.value || !hours.value ||
        !default_deadline.value || !deadline_key.value) return nullptr;
    Py_ssize_t route_count=PyList_GET_SIZE(routes);
    for (Py_ssize_t i=0;i<PyTuple_GET_SIZE(specs);++i) {
        PyObject* spec=PyTuple_GET_ITEM(specs,i);
        PyObject *token=PyTuple_GET_ITEM(spec,0),*title=PyTuple_GET_ITEM(spec,1),
            *rank=PyTuple_GET_ITEM(spec,2),*reward=PyTuple_GET_ITEM(spec,3),
            *merit=PyTuple_GET_ITEM(spec,4),*gain=PyTuple_GET_ITEM(spec,5);
        I shift;
        if (!integer(PyTuple_GET_ITEM(spec,6),shift)) return PyErr_Occurred() ? nullptr : unsupported();
        PyObject* route=Py_None;
        if (route_count) {
            PyObject* route_entry=PyList_GET_ITEM(routes,static_cast<Py_ssize_t>(shift%route_count));
            if (!PyDict_Check(route_entry) || !(route=get(route_entry,"id"))) return unsupported();
        }
        PyObject* entry=PyDict_GetItemWithError(templates,token);
        PyObject* cached_offer=nullptr;
        if (entry && PyTuple_Check(entry) && PyTuple_GET_SIZE(entry) == 3) cached_offer=PyTuple_GET_ITEM(entry,1);
        PyObject* old_context=entry && PyTuple_Check(entry) && PyTuple_GET_SIZE(entry)==3 ? PyTuple_GET_ITEM(entry,0) : nullptr;
        PyObject* cached_ident=old_context && PyTuple_Check(old_context) && PyTuple_GET_SIZE(old_context)==8 ? PyTuple_GET_ITEM(old_context,7) : nullptr;
        Ref ident(cached_ident ? Py_NewRef(cached_ident) : PyUnicode_Concat(base.value,token));
        if (!ident.value) return nullptr;
        int claimed=PySet_Contains(occupied,ident.value);
        if (claimed<0) return nullptr;
        PyObject* cooldown=PyDict_GetItemWithError(cooldowns,ident.value);
        int cooling=cooldown ? PyObject_RichCompareBool(cooldown,day_object,Py_GT) : 0;
        if (cooling<0) return nullptr;
        if (claimed || cooling) continue;
        int expensive=PyObject_RichCompareBool(reward,stones,Py_GT);
        if (expensive<0) return nullptr;
        if (expensive) continue;
        PyObject* old=PyDict_GetItemWithError(previous,ident.value);
        bool reusable=false;
        if (cached_offer && old == cached_offer && PyDict_Check(cached_offer)) {
            PyObject* stamp=PyTuple_GET_ITEM(entry,0);
            if (PyTuple_Check(stamp) && PyTuple_GET_SIZE(stamp) == 8) {
                PyObject* wanted[] = {host,coord,clan,route,reason,role,spec};
                reusable=true;
                for (int index=0;index<7 && reusable;++index)
                    reusable=same(PyTuple_GET_ITEM(stamp,index),wanted[index]);
                if (PyErr_Occurred()) return nullptr;
                if (reusable) {
                    Ref revision(PyObject_GetAttrString(cached_offer,"revision"));
                    if (!revision.value) return nullptr;
                    reusable=same(revision.value,PyTuple_GET_ITEM(entry,2));
                    PyObject* offer_coord=get(cached_offer,"coord");
                    if (!offer_coord || !PyList_Check(offer_coord) || PyList_GET_SIZE(offer_coord) != PyTuple_GET_SIZE(coord)) reusable=false;
                    for (Py_ssize_t index=0;reusable && index<PyTuple_GET_SIZE(coord);++index)
                        reusable=same(PyList_GET_ITEM(offer_coord,index),PyTuple_GET_ITEM(coord,index));
                    if (PyErr_Occurred()) return nullptr;
                }
            }
        }
        if (reusable) {
            if (PyDict_SetItem(offers,ident.value,cached_offer)<0) return nullptr;
            continue;
        }
        // A changed or claimed notice gets a fresh editable record. An
        // unexpired previous notice retains its existing deadline exactly.
        Ref description(PyDict_New()),coord_list(PySequence_List(coord));
        if (!description.value || !coord_list.value) return nullptr;
        if (!put(description.value,"id",ident.value) || !put(description.value,"clan",key) ||
            !put(description.value,"coord",coord_list.value) || !put(description.value,"clan_name",clan) ||
            !put(description.value,"kind",watch.value) || !put(description.value,"title",title) ||
            !put(description.value,"reason",reason) || !put(description.value,"reward",reward) ||
            !put(description.value,"merit",merit) || !put(description.value,"issuer",host) ||
            !put(description.value,"role",role) || !put(description.value,"rank",rank) ||
            !put(description.value,"duration",hours.value) || !put(description.value,"hours",hours.value) ||
            !put(description.value,"member",Py_True) || !put(description.value,"deadline",default_deadline.value) ||
            !put(description.value,"status",status.value) || !put(description.value,"hall",Py_True) ||
            !put(description.value,"route",route) || !put(description.value,"security_gain",gain)) return nullptr;
        Ref offer(PyObject_CallFunctionObjArgs(offer_type,description.value,nullptr));
        if (!offer.value) return nullptr;
        PyObject* old_deadline=old && PyDict_Check(old) ? get(old,"deadline") : default_deadline.value;
        if (!old_deadline || PyObject_SetItem(offer.value,deadline_key.value,old_deadline)<0 ||
            PyDict_SetItem(offers,ident.value,offer.value)<0) return nullptr;
        Ref context(PyTuple_Pack(8,host,coord,clan,route,reason,role,spec,ident.value));
        Ref revision(PyObject_GetAttrString(offer.value,"revision"));
        Ref cached(context.value && revision.value ? PyTuple_Pack(3,context.value,offer.value,revision.value) : nullptr);
        if (!cached.value || PyDict_SetItem(templates,token,cached.value)<0) return nullptr;
        while (PyDict_Size(templates)>128) {
            Py_ssize_t pos=0; PyObject *first,*value;
            if (!PyDict_Next(templates,&pos,&first,&value) || PyDict_DelItem(templates,first)<0) return nullptr;
        }
    }
    Py_RETURN_TRUE;
}
}

static PyObject* py_watch_offers(PyObject*,PyObject* args) {
    try { return mission_watch::post(args); }
    catch (const std::bad_alloc&) { return PyErr_NoMemory(); }
}
