// Exact range roster kernel. Included after simulation_native.cpp's checked
// integer helpers; no per-resident state or names are constructed here.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstring>
#include <new>
#include <vector>

namespace roster_kernel {
constexpr I year_days = 360;
constexpr I adult_days = 15 * year_days;

struct Ref {
    PyObject* value;
    explicit Ref(PyObject* object=nullptr) : value(object) {}
    ~Ref() { Py_XDECREF(value); }
    Ref(const Ref&) = delete;
    Ref& operator=(const Ref&) = delete;
};
struct Cohort { I first,end,born,rank; bool excluded,servant,guard,support; };
struct Band { I first,end,rank; bool dead,hungry,ready; };
struct Interval { I first,last; };
constexpr const char* cohort_capsule = "cultivation.roster.cohorts.v2";

static bool subtract(I a, I b, I& out) {
    if ((b > 0 && a < LOW+b) || (b < 0 && a > HIGH+b)) return false;
    out = a-b; return true;
}

static bool attribute_integer(PyObject* object, const char* name, I& value) {
    Ref attribute(PyObject_GetAttrString(object,name));
    return attribute.value && integer(attribute.value,value);
}

// ResidentGu's _Band intentionally keeps old feeding values in its base dict
// while the current values live on _clock. Static owner geometry never does.
// Other mapping subclasses retain their own __getitem__ semantics.
static bool ordinary_band(PyObject* object) {
    const char* name = Py_TYPE(object)->tp_name;
    return PyDict_CheckExact(object) || (PyDict_Check(object) &&
        (!std::strcmp(name,"_Band") || !std::strcmp(name,"_PlainBand")));
}

static PyObject* band_field(PyObject* object, PyObject* key, bool ordinary) {
    if (!ordinary) return PyObject_GetItem(object,key);
    PyObject* value = PyDict_GetItemWithError(object,key);
    Py_XINCREF(value);
    return value;
}

static bool load_band(PyObject* object, PyObject* first_key, PyObject* count_key,
                      PyObject* rank_key, PyObject* dead_key, PyObject* missed_key,
                      Band& band) {
    bool ordinary = ordinary_band(object);
    Ref first(band_field(object,first_key,ordinary));
    Ref count(band_field(object,count_key,ordinary));
    Ref rank(band_field(object,rank_key,ordinary));
    I number;
    if (!first.value || !count.value || !rank.value || !integer(first.value,band.first) ||
        !integer(count.value,number) || !integer(rank.value,band.rank) ||
        band.first < 0 || number <= 0 || band.rank < 0 || !add(band.first,number,band.end)) return false;
    bool shared_clock = ordinary && !std::strcmp(Py_TYPE(object)->tp_name,"_Band");
    Ref clock(shared_clock ? PyObject_GetAttrString(object,"_clock") : nullptr);
    if (!clock.value && PyErr_Occurred()) {
        if (!PyErr_ExceptionMatches(PyExc_AttributeError)) return false;
        PyErr_Clear();
    }
    Ref dead(clock.value && clock.value != Py_None ? PyObject_GetAttrString(clock.value,"dead") :
             band_field(object,dead_key,ordinary));
    Ref missed(clock.value && clock.value != Py_None ? PyObject_GetAttrString(clock.value,"missed_since") :
               band_field(object,missed_key,ordinary));
    if (!dead.value || !missed.value) return false;
    int is_dead = PyObject_IsTrue(dead.value);
    if (is_dead < 0) return false;
    band.dead = is_dead != 0;
    band.hungry = missed.value != Py_None;
    band.ready = !band.dead && !band.hungry;
    return true;
}

static void append_interval(std::vector<Interval>& intervals, I start, I end) {
    I first = start/5, last = (end-1)/5;
    if (!intervals.empty() && first <= intervals.back().last+1)
        intervals.back().last = std::max(last,intervals.back().last);
    else intervals.push_back({first,last});
}

static bool calculate(const std::vector<Cohort>& cohorts, const std::vector<Band>& primary,
                      bool filter_gu, bool is_gu, I day,
                      std::vector<Interval>& intervals, std::vector<I>& ends,
                      I& total, I& expires, bool& expires_finite) {
    size_t band_index = 0;
    total = 0;
    expires_finite = false;
    for (const Cohort& cohort : cohorts) {
        I elapsed;
        if (!subtract(day,cohort.born,elapsed)) return false;
        bool rank_eligible = is_gu ? cohort.rank > 0 : cohort.rank == 0 && !cohort.servant;
        if (!cohort.excluded && rank_eligible) {
            I remainder = elapsed%year_days;
            if (remainder < 0) remainder += year_days;
            I birthday;
            if (!add(day,year_days-remainder,birthday)) return false;
            if (!expires_finite || birthday < expires) { expires = birthday; expires_finite = true; }
        }
        if (cohort.excluded || elapsed < adult_days || !rank_eligible) continue;
        if (!filter_gu) {
            append_interval(intervals,cohort.first,cohort.end);
            continue;
        }
        while (band_index < primary.size() && primary[band_index].end <= cohort.first) ++band_index;
        for (size_t index=band_index; index < primary.size() && primary[index].first < cohort.end; ++index) {
            const Band& band = primary[index];
            if (band.ready && band.rank <= cohort.rank)
                append_interval(intervals,std::max(cohort.first,band.first),std::min(cohort.end,band.end));
        }
    }
    for (const Interval& interval : intervals) {
        I count = interval.last-interval.first+1;
        if (!add(total,count,total)) return false;
        ends.push_back(total);
    }
    return true;
}

static bool load_cohorts(PyObject* cohorts_object, PyObject* excluded_object,
                         std::vector<Cohort>& cohorts) {
    Ref cohorts_sequence(PySequence_Fast(cohorts_object,"Population cohorts must be a sequence."));
    if (!cohorts_sequence.value) return false;
    Py_ssize_t count = PySequence_Fast_GET_SIZE(cohorts_sequence.value);
    cohorts.reserve(static_cast<size_t>(count));
    using F=cohort_fields::Slots;F fields;fields.reset(count?PySequence_Fast_GET_ITEM(cohorts_sequence.value,0):nullptr);
    auto read=[&](PyObject* object,F::Field key,I& result){auto value=fields.get(object,key);return integer(value.p,result);};
    I previous = 0;
    for (Py_ssize_t index=0; index<count; ++index) {
        PyObject* object = PySequence_Fast_GET_ITEM(cohorts_sequence.value,index);
        Cohort cohort{}; I number;
        if (!read(object,F::FIRST,cohort.first) || !read(object,F::COUNT,number) ||
            !read(object,F::BORN,cohort.born) || !read(object,F::RANK,cohort.rank))
            return false;
        if (cohort.first < previous || number <= 0 || cohort.rank < 0 ||
            !add(cohort.first,number,cohort.end)) return false;
        previous = cohort.end;
        Ref job(fields.get(object,F::JOB).take());
        if (!job.value) return false;
        if (!PyUnicode_Check(job.value)) return false;
        int excluded = PySet_Contains(excluded_object,job.value);
        if (excluded < 0) return false;
        cohort.excluded = excluded != 0;
        cohort.servant = PyUnicode_CompareWithASCIIString(job.value,"Servant") == 0;
        cohort.guard = PyUnicode_CompareWithASCIIString(job.value,"Gu guard") == 0;
        cohort.support = PyUnicode_CompareWithASCIIString(job.value,"Gu farmer") == 0 ||
                         PyUnicode_CompareWithASCIIString(job.value,"Resource keeper") == 0 ||
                         PyUnicode_CompareWithASCIIString(job.value,"Gu artisan") == 0;
        cohorts.push_back(cohort);
    }
    return true;
}

static void release_cohorts(PyObject* capsule) {
    void* pointer = PyCapsule_GetPointer(capsule,cohort_capsule);
    if (pointer) delete static_cast<std::vector<Cohort>*>(pointer);
    else PyErr_Clear();
}

static PyObject* pack_cohorts(PyObject* args) {
    PyObject *cohorts_object,*excluded_object;
    if (!PyArg_ParseTuple(args,"OO",&cohorts_object,&excluded_object)) return nullptr;
    if (!PyAnySet_Check(excluded_object)) return unsupported();
    std::vector<Cohort>* rows = new std::vector<Cohort>();
    try {
        if (!load_cohorts(cohorts_object,excluded_object,*rows)) {
            delete rows;
            return PyErr_Occurred() ? nullptr : unsupported();
        }
    } catch (...) { delete rows; throw; }
    PyObject* capsule = PyCapsule_New(rows,cohort_capsule,release_cohorts);
    if (!capsule) delete rows;
    return capsule;
}

static PyObject* implementation(PyObject* args) {
    PyObject *cohorts_object,*primary_object,*day_object,*excluded_object;
    int is_gu;
    if (!PyArg_ParseTuple(args,"OOOpO",&cohorts_object,&primary_object,&day_object,&is_gu,&excluded_object))
        return nullptr;
    I day;
    if (!integer(day_object,day) || !PyAnySet_Check(excluded_object))
        return PyErr_Occurred() ? nullptr : unsupported();
    std::vector<Cohort> loaded_cohorts;
    const std::vector<Cohort>* cohort_rows = nullptr;
    if (PyCapsule_IsValid(cohorts_object,cohort_capsule))
        cohort_rows = static_cast<std::vector<Cohort>*>(PyCapsule_GetPointer(cohorts_object,cohort_capsule));
    else {
        if (!load_cohorts(cohorts_object,excluded_object,loaded_cohorts))
            return PyErr_Occurred() ? nullptr : unsupported();
        cohort_rows = &loaded_cohorts;
    }
    bool filter_gu = is_gu && primary_object != Py_None;
    std::vector<Band> primary;
    if (filter_gu) {
        Ref primary_sequence(PySequence_Fast(primary_object,"Primary Gu must be a sequence."));
        if (!primary_sequence.value) return nullptr;
        Ref first_key(PyUnicode_InternFromString("first")),count_key(PyUnicode_InternFromString("count")),
            rank_key(PyUnicode_InternFromString("rank")),dead_key(PyUnicode_InternFromString("dead")),
            missed_key(PyUnicode_InternFromString("missed_since"));
        if (!first_key.value || !count_key.value || !rank_key.value || !dead_key.value || !missed_key.value)
            return nullptr;
        Py_ssize_t count = PySequence_Fast_GET_SIZE(primary_sequence.value);
        primary.reserve(static_cast<size_t>(count));
        I previous = 0;
        for (Py_ssize_t index=0; index<count; ++index) {
            Band band{};
            if (!load_band(PySequence_Fast_GET_ITEM(primary_sequence.value,index),first_key.value,count_key.value,
                           rank_key.value,dead_key.value,missed_key.value,band))
                return PyErr_Occurred() ? nullptr : unsupported();
            if (band.first < previous) return unsupported();
            previous = band.end;
            primary.push_back(band);
        }
    }
    std::vector<Interval> intervals;
    std::vector<I> ends;
    I total=0,expires=0; bool finite=false,ok=false,memory_failed=false;
    Py_BEGIN_ALLOW_THREADS
    try { ok = calculate(*cohort_rows,primary,filter_gu,is_gu != 0,day,intervals,ends,total,expires,finite); }
    catch (const std::bad_alloc&) { memory_failed = true; }
    Py_END_ALLOW_THREADS
    if (memory_failed) return PyErr_NoMemory();
    if (!ok) return unsupported();
    Ref interval_list(PyList_New(static_cast<Py_ssize_t>(intervals.size())));
    Ref ends_list(PyList_New(static_cast<Py_ssize_t>(ends.size())));
    if (!interval_list.value || !ends_list.value) return nullptr;
    for (size_t index=0; index<intervals.size(); ++index) {
        PyObject* interval = Py_BuildValue("(LL)",static_cast<long long>(intervals[index].first),
                                         static_cast<long long>(intervals[index].last));
        PyObject* end = PyLong_FromLongLong(ends[index]);
        if (!interval || !end) { Py_XDECREF(interval); Py_XDECREF(end); return nullptr; }
        PyList_SET_ITEM(interval_list.value,static_cast<Py_ssize_t>(index),interval);
        PyList_SET_ITEM(ends_list.value,static_cast<Py_ssize_t>(index),end);
    }
    Ref total_object(PyLong_FromLongLong(total));
    Ref expires_object(finite ? PyLong_FromLongLong(expires) : PyFloat_FromDouble(INFINITY));
    if (!total_object.value || !expires_object.value) return nullptr;
    return PyTuple_Pack(4,interval_list.value,ends_list.value,total_object.value,expires_object.value);
}
} // namespace roster_kernel

static PyObject* py_roster(PyObject*, PyObject* args) {
    try { return roster_kernel::implementation(args); }
    catch (const market_flow::Error&) { return nullptr; }
    catch (const std::bad_alloc&) { return PyErr_NoMemory(); }
}

static PyObject* py_pack_roster_cohorts(PyObject*, PyObject* args) {
    try { return roster_kernel::pack_cohorts(args); }
    catch (const market_flow::Error&) { return nullptr; }
    catch (const std::bad_alloc&) { return PyErr_NoMemory(); }
}
