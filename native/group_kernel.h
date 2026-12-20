// Exact bounded NPC group queries over the shared packed demographic index.
// Included after roster_kernel.h. Detailed display records remain in Python.
#pragma once
#include <array>

namespace group_kernel {
using roster_kernel::Ref;
using roster_kernel::Cohort;
using roster_kernel::Band;

static size_t cohort_index(const std::vector<Cohort>& rows, I serial) {
    auto end = std::upper_bound(rows.begin(),rows.end(),serial,
        [](I value,const Cohort& row) { return value < row.first; });
    if (end == rows.begin()) return rows.size();
    --end;
    return serial < end->end ? static_cast<size_t>(end-rows.begin()) : rows.size();
}

struct BandKeys {
    Ref first{PyUnicode_InternFromString("first")},count{PyUnicode_InternFromString("count")},
        rank{PyUnicode_InternFromString("rank")},dead{PyUnicode_InternFromString("dead")},
        missed{PyUnicode_InternFromString("missed_since")};
    bool valid() const { return first.value && count.value && rank.value && dead.value && missed.value; }
};

static bool find_band(PyObject* pair, I serial, Band& band, bool& found,const BandKeys& keys) {
    found = false;
    if (!PyTuple_Check(pair) || PyTuple_GET_SIZE(pair) != 2) return false;
    PyObject* starts = PyTuple_GET_ITEM(pair,0);
    PyObject* bands = PyTuple_GET_ITEM(pair,1);
    if (!PyList_Check(starts) || !PyList_Check(bands) || PyList_GET_SIZE(starts) != PyList_GET_SIZE(bands)) return false;
    Py_ssize_t low=0,high=PyList_GET_SIZE(starts);
    while (low < high) {
        Py_ssize_t mid = low+(high-low)/2;
        I start;
        if (!integer(PyList_GET_ITEM(starts,mid),start)) return false;
        if (start <= serial) low=mid+1; else high=mid;
    }
    if (!low) return true;
    if (!roster_kernel::load_band(PyList_GET_ITEM(bands,low-1),keys.first.value,keys.count.value,keys.rank.value,
                                  keys.dead.value,keys.missed.value,band)) return false;
    found = serial >= band.first && serial < band.end;
    return true;
}

static bool primary_ready(PyObject* slots, I serial, I rank, bool& ready,const BandKeys& keys) {
    ready = true;
    if (slots == Py_None) return true;
    Ref zero(PyLong_FromLong(0));
    if (!zero.value) return false;
    PyObject* primary = PyDict_GetItemWithError(slots,zero.value);
    if (!primary) { ready=false; return !PyErr_Occurred(); }
    Band band{}; bool found;
    if (!find_band(primary,serial,band,found,keys)) return false;
    ready = found && band.ready && band.rank <= rank;
    return true;
}

static bool eligible(const Cohort& cohort, I day, bool is_gu, I& age) {
    I elapsed;
    if (!roster_kernel::subtract(day,cohort.born,elapsed)) return false;
    age = elapsed < 0 ? 0 : elapsed/roster_kernel::year_days;
    return age >= 15 && !cohort.excluded &&
           (is_gu ? cohort.rank > 0 : cohort.rank == 0 && !cohort.servant);
}

static PyObject* readiness(PyObject* args) {
    PyObject *geometry,*slots,*day_object,*serials_object,*roles,*rank_object;
    int is_gu;
    if (!PyArg_ParseTuple(args,"OOOOpOO",&geometry,&slots,&day_object,&serials_object,&is_gu,&roles,&rank_object)) return nullptr;
    if (!PyCapsule_IsValid(geometry,roster_kernel::cohort_capsule) ||
        (slots != Py_None && !PyDict_Check(slots)) || !PyDict_Check(roles)) return unsupported();
    I day,required;
    if (!integer(day_object,day) || !integer(rank_object,required)) return PyErr_Occurred() ? nullptr : unsupported();
    auto* rows = static_cast<std::vector<Cohort>*>(PyCapsule_GetPointer(geometry,roster_kernel::cohort_capsule));
    Ref serials(PySequence_Fast(serials_object,"Members must be a sequence."));
    if (!serials.value) return nullptr;
    BandKeys keys;
    if (!keys.valid()) return nullptr;
    I rank=0; size_t surviving=0; bool leader=false;
    for (Py_ssize_t i=0;i<PySequence_Fast_GET_SIZE(serials.value);++i) {
        I serial,age;
        if (!integer(PySequence_Fast_GET_ITEM(serials.value,i),serial)) return PyErr_Occurred() ? nullptr : unsupported();
        if (serial < 0) continue;
        size_t index=cohort_index(*rows,serial);
        if (index == rows->size()) continue;
        I elapsed;
        if (!roster_kernel::subtract(day,(*rows)[index].born,elapsed)) return unsupported();
        if (!eligible((*rows)[index],day,is_gu!=0,age)) continue;
        bool ready=true;
        if (is_gu && !primary_ready(slots,serial,(*rows)[index].rank,ready,keys)) return PyErr_Occurred() ? nullptr : unsupported();
        if (!ready) continue;
        ++surviving; rank=std::max(rank,(*rows)[index].rank);
        Ref key(PyUnicode_FromFormat("%lld",static_cast<long long>(serial)));
        if (!key.value) return nullptr;
        PyObject* role=PyDict_GetItemWithError(roles,key.value);
        if (role && PyUnicode_Check(role) && PyUnicode_CompareWithASCIIString(role,"leader") == 0) leader=true;
        else if (PyErr_Occurred()) return nullptr;
    }
    return PyBool_FromLong(surviving >= 3 && leader && (!is_gu || rank >= required));
}

struct Person {
    I serial,age,rank;
    size_t cohort;
    bool guard=false,support=false,scout=false,defense=false,used=false;
};

static bool better(const Person& left,const Person& right,int role) {
    if (role == 0) {
        if (left.rank != right.rank) return left.rank > right.rank;
        if (left.age != right.age) return left.age > right.age;
    } else if (role == 1) {
        if (left.guard != right.guard) return left.guard;
        if (left.rank != right.rank) return left.rank > right.rank;
    } else if (role == 2) {
        if (left.scout != right.scout) return left.scout;
        if (left.age != right.age) return left.age > right.age;
    } else if (role == 3) {
        if (left.support != right.support) return left.support;
        if (left.rank != right.rank) return left.rank > right.rank;
    } else {
        if (left.defense != right.defense) return left.defense;
        if (left.rank != right.rank) return left.rank > right.rank;
    }
    return left.serial < right.serial;
}

static PyObject* group(PyObject* args) {
    PyObject *geometry,*cohorts_object,*slots,*bucket_object,*day_object;
    int is_gu,compact=0;
    if (!PyArg_ParseTuple(args,"OOOOOp|p",&geometry,&cohorts_object,&slots,&bucket_object,&day_object,&is_gu,&compact)) return nullptr;
    if (!PyCapsule_IsValid(geometry,roster_kernel::cohort_capsule) ||
        (slots != Py_None && !PyDict_Check(slots))) return unsupported();
    I bucket,day,start,end;
    if (!integer(bucket_object,bucket) || !integer(day_object,day) || bucket < 0 ||
        !mul(bucket,5,start) || !add(start,5,end)) return PyErr_Occurred() ? nullptr : unsupported();
    auto* rows=static_cast<std::vector<Cohort>*>(PyCapsule_GetPointer(geometry,roster_kernel::cohort_capsule));
    Ref cohorts(compact ? nullptr : PySequence_Fast(cohorts_object,"Cohorts must be a sequence."));
    if (!compact && !cohorts.value) return nullptr;
    if (!compact && PySequence_Fast_GET_SIZE(cohorts.value) != static_cast<Py_ssize_t>(rows->size())) return unsupported();
    Ref members(PyList_New(0));
    if (!members.value) return nullptr;
    BandKeys keys;
    if (!keys.valid()) return nullptr;
    std::array<Person,5> people{}; size_t count=0;
    for (I serial=start;serial<end;++serial) {
        size_t index=cohort_index(*rows,serial); I age;
        if (index == rows->size()) continue;
        I elapsed;
        if (!roster_kernel::subtract(day,(*rows)[index].born,elapsed)) return unsupported();
        if (!eligible((*rows)[index],day,is_gu!=0,age)) continue;
        Ref worms(compact ? nullptr : PyList_New(0));
        if (!compact && !worms.value) return nullptr;
        bool ready=slots == Py_None,scout=false,defense=false;
        if (slots != Py_None) {
            Py_ssize_t position=0; PyObject *slot,*pair;
            while (PyDict_Next(slots,&position,&slot,&pair)) {
                Band band{}; bool found;
                if (!find_band(pair,serial,band,found,keys)) return PyErr_Occurred() ? nullptr : unsupported();
                if (!found || band.dead) continue;
                I slot_number;
                if (!integer(slot,slot_number)) return PyErr_Occurred() ? nullptr : unsupported();
                if (!compact) {
                    Ref worm(Py_BuildValue("{s:O,s:L,s:O}","slot",slot,"rank",static_cast<long long>(band.rank),
                                           "hungry",band.hungry ? Py_True : Py_False));
                    if (!worm.value || PyList_Append(worms.value,worm.value)<0) return nullptr;
                }
                if (slot_number == 0 && band.ready && band.rank <= (*rows)[index].rank) ready=true;
                if (slot_number == 1 && !band.hungry) defense=true;
                if (slot_number == 2 && !band.hungry) scout=true;
            }
        }
        if (is_gu && !ready) continue;
        PyObject* person_object;
        if (compact) person_object=Py_BuildValue("{s:L}","serial",static_cast<long long>(serial));
        else {
            PyObject* cohort=PySequence_Fast_GET_ITEM(cohorts.value,index);
            Ref job(PyObject_GetAttrString(cohort,"job"));
            Ref status(PyObject_GetAttrString(cohort,"status"));
            if (!job.value || !status.value) return nullptr;
            person_object=Py_BuildValue("{s:L,s:L,s:O,s:O,s:L,s:O,s:O}",
                "serial",static_cast<long long>(serial),"age",static_cast<long long>(age),
                "job",job.value,"status",status.value,"rank",static_cast<long long>((*rows)[index].rank),
                "gu_simulated",slots != Py_None ? Py_True : Py_False,"gu",worms.value);
        }
        Ref person(person_object);
        if (!person.value || PyList_Append(members.value,person.value)<0) return nullptr;
        Person p{};
        p.serial=serial; p.age=age; p.rank=(*rows)[index].rank; p.cohort=index; p.scout=scout; p.defense=defense;
        p.guard=(*rows)[index].guard;
        p.support=(*rows)[index].support;
        if (PyErr_Occurred()) return nullptr;
        people[count++]=p;
    }
    if (!count) Py_RETURN_NONE;
    Ref roles(PyDict_New());
    if (!roles.value) return nullptr;
    const char* names[] = {"leader","frontline","scout","support","defense"};
    size_t leader=0;
    for (size_t role=0;role<count;++role) {
        size_t best=count;
        for (size_t i=0;i<count;++i)
            if (!people[i].used && (best == count || better(people[i],people[best],static_cast<int>(role)))) best=i;
        people[best].used=true;
        if (!role) leader=best;
        Ref key(PyUnicode_FromFormat("%lld",static_cast<long long>(people[best].serial)));
        Ref value(PyUnicode_FromString(names[role]));
        if (!key.value || !value.value || PyDict_SetItem(roles.value,key.value,value.value)<0) return nullptr;
    }
    Ref ident(PyUnicode_FromFormat("%s:%lld",is_gu ? "Gu" : "Mortal",static_cast<long long>(bucket)));
    if (!ident.value) return nullptr;
    return Py_BuildValue("{s:O,s:s,s:L,s:s,s:O,s:L,s:O,s:L}",
        "id",ident.value,"kind",is_gu ? "Gu" : "Mortal","bucket",static_cast<long long>(bucket),
        "name","","members",members.value,"rank",static_cast<long long>(people[leader].rank),
        "roles",roles.value,"leader",static_cast<long long>(people[leader].serial));
}
} // namespace group_kernel

static PyObject* py_group_ready(PyObject*,PyObject* args) {
    try { return group_kernel::readiness(args); }
    catch (const std::bad_alloc&) { return PyErr_NoMemory(); }
}
static PyObject* py_group(PyObject*,PyObject* args) {
    try { return group_kernel::group(args); }
    catch (const std::bad_alloc&) { return PyErr_NoMemory(); }
}
