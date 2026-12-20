// One atomic four-crew dispatch. Selection arithmetic and Gu-band reads are
// shared across all attempts, while canonical tasks still hold ordinary data.
#pragma once
#include <memory>
#include <unordered_map>

namespace mission_batch {
using roster_kernel::Ref;
using group_kernel::Person;
using mission_dispatch::get;
using mission_dispatch::put;
using mission_dispatch::put_integer;

struct RangeIndex {
    std::vector<roster_kernel::Interval> intervals;
    std::vector<I> ends;
    PyObject* interval_object=nullptr;
    PyObject* end_object=nullptr;
    I interval_revision=0,end_revision=0,total=0;
    ~RangeIndex() { Py_XDECREF(interval_object); Py_XDECREF(end_object); }
};
constexpr const char* range_capsule="cultivation.missions.roster.v1";
static void delete_ranges(PyObject* capsule) {
    auto* ranges=static_cast<RangeIndex*>(PyCapsule_GetPointer(capsule,range_capsule));
    delete ranges;
}
struct Roster {
    const std::vector<roster_kernel::Interval>* intervals=nullptr;
    const std::vector<I>* ends=nullptr;
    I total=0,cursor=0;
};

static bool roster(PyObject* object,PyObject* cursor,Roster& out) {
    Ref intervals(PyObject_GetAttrString(object,"intervals"));
    Ref ends(PyObject_GetAttrString(object,"ends"));
    Ref total(PyObject_GetAttrString(object,"total"));
    if (!intervals.value || !ends.value || !total.value) return false;
    if (!PyList_Check(intervals.value) || !PyList_Check(ends.value) ||
        PyList_GET_SIZE(intervals.value)!=PyList_GET_SIZE(ends.value) ||
        !integer(total.value,out.total) || !integer(cursor,out.cursor) || out.total<0 || out.cursor<0) return false;
    // Private range lists retain public list behavior while exposing edits.
    // Their integer pair contents are immutable, so these stamps are enough
    // to reuse the native index without copying every range on every day.
    if (std::strcmp(Py_TYPE(intervals.value)->tp_name,"_RosterRanges") ||
        std::strcmp(Py_TYPE(ends.value)->tp_name,"_RosterRanges")) return false;
    Ref interval_revision(PyObject_GetAttrString(intervals.value,"revision"));
    Ref end_revision(PyObject_GetAttrString(ends.value,"revision"));
    I a_revision,b_revision;
    if (!interval_revision.value || !end_revision.value || !integer(interval_revision.value,a_revision) ||
        !integer(end_revision.value,b_revision)) return false;
    Ref cached(PyObject_GetAttrString(object,"_mission_ranges"));
    if (!cached.value) {
        if (!PyErr_ExceptionMatches(PyExc_AttributeError)) return false;
        PyErr_Clear();
    }
    RangeIndex* index=cached.value && PyCapsule_IsValid(cached.value,range_capsule) ?
        static_cast<RangeIndex*>(PyCapsule_GetPointer(cached.value,range_capsule)) : nullptr;
    if (index && index->interval_object==intervals.value && index->end_object==ends.value &&
        index->interval_revision==a_revision && index->end_revision==b_revision && index->total==out.total) {
        out.intervals=&index->intervals; out.ends=&index->ends;
        return out.cursor<=HIGH-80;
    }
    std::unique_ptr<RangeIndex> fresh(new RangeIndex());
    fresh->interval_object=Py_NewRef(intervals.value); fresh->end_object=Py_NewRef(ends.value);
    fresh->interval_revision=a_revision; fresh->end_revision=b_revision; fresh->total=out.total;
    for (Py_ssize_t i=0;i<PyList_GET_SIZE(ends.value);++i) {
        PyObject* pair=PyList_GET_ITEM(intervals.value,i); I first,last,end;
        if (!PyTuple_Check(pair) || PyTuple_GET_SIZE(pair)!=2 ||
            !integer(PyTuple_GET_ITEM(pair,0),first) || !integer(PyTuple_GET_ITEM(pair,1),last) ||
            !integer(PyList_GET_ITEM(ends.value,i),end) || first<0 || last<first || last>(HIGH-5)/5 ||
            end<=0 || (!fresh->ends.empty() && end<=fresh->ends.back())) return false;
        fresh->intervals.push_back({first,last}); fresh->ends.push_back(end);
    }
    if (!(fresh->ends.empty() ? out.total==0 : fresh->ends.back()==out.total) || out.cursor>HIGH-80) return false;
    Ref packed(PyCapsule_New(fresh.get(),range_capsule,delete_ranges));
    if (!packed.value) return false;
    index=fresh.release();
    if (PyObject_SetAttrString(object,"_mission_ranges",packed.value)<0) return false;
    out.intervals=&index->intervals; out.ends=&index->ends;
    return true;
}

struct Bands {
    group_kernel::BandKeys keys;
    std::unordered_map<PyObject*,roster_kernel::Band> decoded;
    bool find(PyObject* pair,I serial,roster_kernel::Band& band,bool& found) {
        found=false;
        if (!PyTuple_Check(pair) || PyTuple_GET_SIZE(pair)!=2) return false;
        PyObject* starts=PyTuple_GET_ITEM(pair,0); PyObject* bands=PyTuple_GET_ITEM(pair,1);
        if (!PyList_Check(starts) || !PyList_Check(bands) || PyList_GET_SIZE(starts)!=PyList_GET_SIZE(bands)) return false;
        Py_ssize_t low=0,high=PyList_GET_SIZE(starts);
        while (low<high) {
            Py_ssize_t mid=low+(high-low)/2; I first;
            if (!integer(PyList_GET_ITEM(starts,mid),first)) return false;
            if (first<=serial) low=mid+1; else high=mid;
        }
        if (!low) return true;
        PyObject* object=PyList_GET_ITEM(bands,low-1);
        auto cached=decoded.find(object);
        if (cached==decoded.end()) {
            roster_kernel::Band value{};
            if (!roster_kernel::load_band(object,keys.first.value,keys.count.value,keys.rank.value,
                keys.dead.value,keys.missed.value,value)) return false;
            cached=decoded.emplace(object,value).first;
        }
        band=cached->second; found=serial>=band.first && serial<band.end;
        return true;
    }
};

static PyObject* compact(const std::vector<roster_kernel::Cohort>& cohorts,PyObject* slots,
                         I bucket,I day,bool gu,Bands& cache) {
    std::array<Person,5> people{}; size_t count=0;
    for (I serial=bucket*5;serial<bucket*5+5;++serial) {
        size_t index=group_kernel::cohort_index(cohorts,serial); I age;
        if (index==cohorts.size()) continue;
        I elapsed;
        if (!roster_kernel::subtract(day,cohorts[index].born,elapsed)) return unsupported();
        if (!group_kernel::eligible(cohorts[index],day,gu,age)) continue;
        bool ready=slots==Py_None,scout=false,defense=false;
        if (slots!=Py_None) {
            Py_ssize_t position=0; PyObject *slot,*pair;
            while (PyDict_Next(slots,&position,&slot,&pair)) {
                roster_kernel::Band band{}; bool found;
                if (!cache.find(pair,serial,band,found)) return PyErr_Occurred() ? nullptr : unsupported();
                if (!found || band.dead) continue;
                I number;
                if (!integer(slot,number)) return PyErr_Occurred() ? nullptr : unsupported();
                if (!number && band.ready && band.rank<=cohorts[index].rank) ready=true;
                if (number==1 && !band.hungry) defense=true;
                if (number==2 && !band.hungry) scout=true;
            }
        }
        if (gu && !ready) continue;
        Person person{};
        person.serial=serial; person.age=age; person.rank=cohorts[index].rank; person.cohort=index;
        person.scout=scout; person.defense=defense; person.guard=cohorts[index].guard;
        person.support=cohorts[index].support; people[count++]=person;
    }
    if (!count) Py_RETURN_NONE;
    Ref members(PyList_New(static_cast<Py_ssize_t>(count))),roles(PyDict_New());
    if (!members.value || !roles.value) return nullptr;
    const char* names[]={"leader","frontline","scout","support","defense"};
    std::array<size_t,5> assignments{}; size_t leader=0;
    for (size_t role=0;role<count;++role) {
        size_t best=count;
        for (size_t i=0;i<count;++i)
            if (!people[i].used && (best==count || group_kernel::better(people[i],people[best],static_cast<int>(role)))) best=i;
        people[best].used=true; assignments[best]=role;
        if (!role) leader=best;
        Ref serial(PyUnicode_FromFormat("%lld",static_cast<long long>(people[best].serial)));
        Ref name(PyUnicode_FromString(names[role]));
        if (!serial.value || !name.value || PyDict_SetItem(roles.value,serial.value,name.value)<0) return nullptr;
    }
    for (size_t i=0;i<count;++i) {
        PyObject* person=Py_BuildValue("{s:L,s:s}","serial",static_cast<long long>(people[i].serial),"role",names[assignments[i]]);
        if (!person) return nullptr;
        PyList_SET_ITEM(members.value,static_cast<Py_ssize_t>(i),person);
    }
    Ref ident(PyUnicode_FromFormat("%s:%lld",gu ? "Gu" : "Mortal",static_cast<long long>(bucket)));
    if (!ident.value) return nullptr;
    return Py_BuildValue("{s:O,s:s,s:L,s:s,s:O,s:L,s:O,s:L}",
        "id",ident.value,"kind",gu ? "Gu" : "Mortal","bucket",static_cast<long long>(bucket),"name","",
        "members",members.value,"rank",static_cast<long long>(people[leader].rank),"roles",roles.value,
        "leader",static_cast<long long>(people[leader].serial));
}

static bool occupy(PyObject* busy,PyObject* group) {
    if (group==Py_None) return true;
    PyObject* members=get(group,"members");
    for (Py_ssize_t i=0;i<PyList_GET_SIZE(members);++i)
        if (PySet_Add(busy,get(PyList_GET_ITEM(members,i),"serial"))<0) return false;
    return true;
}

static PyObject* choose(const std::vector<roster_kernel::Cohort>& rows,PyObject* slots,Roster& roster,
                        I day,bool gu,PyObject* busy,Bands& cache) {
    if (!roster.total) Py_RETURN_NONE;
    for (I attempt=0;attempt<std::min<I>(40,roster.total);++attempt) {
        I offset=roster.cursor%roster.total;
        size_t index=static_cast<size_t>(std::upper_bound(roster.ends->begin(),roster.ends->end(),offset)-roster.ends->begin());
        I prior=index ? (*roster.ends)[index-1] : 0;
        I bucket=(*roster.intervals)[index].first+offset-prior;
        Ref group(compact(rows,slots,bucket,day,gu,cache));
        if (!group.value || group.value==Py_NotImplemented) return group.value ? Py_NewRef(group.value) : nullptr;
        ++roster.cursor;
        if (group.value==Py_None) continue;
        PyObject* members=get(group.value,"members");
        if (PyList_GET_SIZE(members)<3) continue;
        bool taken=false;
        for (Py_ssize_t i=0;i<PyList_GET_SIZE(members);++i) {
            int contains=PySet_Contains(busy,get(PyList_GET_ITEM(members,i),"serial"));
            if (contains<0) return nullptr;
            if (contains) { taken=true; break; }
        }
        if (!taken) return Py_NewRef(group.value);
    }
    Py_RETURN_NONE;
}

static PyObject* dispatch(PyObject* args) {
    PyObject *hall,*key,*village,*gu_roster,*mortal_roster,*geometry,*slots,*day_object,
        *population_day,*busy,*offers,*board,*journey;
    if (!PyArg_ParseTuple(args,"OOOOOOOOOOOOO",&hall,&key,&village,&gu_roster,&mortal_roster,
        &geometry,&slots,&day_object,&population_day,&busy,&offers,&board,&journey)) return nullptr;
    if (!PyDict_Check(village) || !PyAnySet_Check(busy) || !PyList_Check(offers) || !PyDict_Check(board) ||
        !PyCapsule_IsValid(geometry,roster_kernel::cohort_capsule) || (slots!=Py_None && !PyDict_Check(slots))) return unsupported();
    I day,pop_day;
    if (!integer(day_object,day) || !integer(population_day,pop_day)) return PyErr_Occurred() ? nullptr : unsupported();
    PyObject* tasks=get(village,"tasks");
    if (!tasks || !PyDict_Check(tasks) || !get(village,"gu_cursor") || !get(village,"mortal_cursor")) return unsupported();
    Roster initial[2];
    if (!roster(gu_roster,get(village,"gu_cursor"),initial[0]) ||
        !roster(mortal_roster,get(village,"mortal_cursor"),initial[1])) return PyErr_Occurred() ? nullptr : unsupported();
    struct Offer { PyObject* object; PyObject* id; I rank; bool gu; };
    std::vector<Offer> notices;
    for (Py_ssize_t i=0;i<PyList_GET_SIZE(offers);++i) {
        PyObject* offer=PyList_GET_ITEM(offers,i); I rank;
        if (!PyDict_Check(offer) || !get(offer,"id") || !get(offer,"kind") || !integer(get(offer,"rank"),rank))
            return PyErr_Occurred() ? nullptr : unsupported();
        PyObject* kind=get(offer,"kind");
        bool gu=mission_dispatch::eq(kind,"watch") || mission_dispatch::eq(kind,"patrol") ||
            mission_dispatch::eq(kind,"escort") || mission_dispatch::eq(kind,"discovery");
        notices.push_back({offer,get(offer,"id"),rank,gu});
    }
    auto* rows=static_cast<std::vector<roster_kernel::Cohort>*>(PyCapsule_GetPointer(geometry,roster_kernel::cohort_capsule));
    Bands cache;
    if (!cache.keys.valid()) return nullptr;
    // Prepare both possible second selections before modifying money/tasks.
    // An unsuccessful first claim does not occupy its crew; a successful one
    // does. Gu and mortal rosters contain disjoint resident IDs.
    PyObject* prepared[2][3]={{nullptr,nullptr,nullptr},{nullptr,nullptr,nullptr}};
    struct Cleanup { PyObject* (*p)[3]; ~Cleanup(){for(int k=0;k<2;++k)for(int n=0;n<3;++n)Py_XDECREF(p[k][n]);} } cleanup{prepared};
    I cursors[2][3]{};
    for (int kind=0;kind<2;++kind) {
        Roster plan=initial[kind];
        prepared[kind][0]=choose(*rows,slots,plan,pop_day,kind==0,busy,cache);
        if (!prepared[kind][0] || prepared[kind][0]==Py_NotImplemented) return PyErr_Occurred() ? nullptr : unsupported();
        cursors[kind][0]=plan.cursor;
        Roster alternate=plan;
        prepared[kind][1]=choose(*rows,slots,plan,pop_day,kind==0,busy,cache);
        if (!prepared[kind][1] || prepared[kind][1]==Py_NotImplemented) return PyErr_Occurred() ? nullptr : unsupported();
        cursors[kind][1]=plan.cursor;
        bool overlap=false;
        if (prepared[kind][0]!=Py_None && prepared[kind][1]!=Py_None) {
            int same=PyObject_RichCompareBool(get(prepared[kind][0],"bucket"),get(prepared[kind][1],"bucket"),Py_EQ);
            if (same<0) return nullptr;
            overlap=same!=0;
        }
        if (!overlap) {
            prepared[kind][2]=Py_NewRef(prepared[kind][1]);
            cursors[kind][2]=cursors[kind][1];
            continue;
        }
        Ref occupied(PySet_New(busy));
        if (!occupied.value || !occupy(occupied.value,prepared[kind][0])) return nullptr;
        prepared[kind][2]=choose(*rows,slots,alternate,pop_day,kind==0,occupied.value,cache);
        if (!prepared[kind][2] || prepared[kind][2]==Py_NotImplemented) return PyErr_Occurred() ? nullptr : unsupported();
        cursors[kind][2]=alternate.cursor;
    }
    int steps=0;
    for (int kind=0;kind<2;++kind) {
        bool first_claimed=false;
        for (int attempt=0;attempt<2;++attempt) {
            if (PyDict_Size(tasks)>=12) return PyLong_FromLong(steps);
            int plan=!attempt ? 0 : first_claimed ? 2 : 1;
            if (!put_integer(village,kind ? "mortal_cursor" : "gu_cursor",cursors[kind][plan])) return nullptr;
            PyObject* group=prepared[kind][plan];
            if (group==Py_None) continue;
            I rank;
            if (!integer(get(group,"rank"),rank)) return nullptr;
            for (const Offer& offer:notices) {
                if (offer.gu!=(kind==0) || rank<offer.rank) continue;
                int present=PyDict_Contains(board,offer.id);
                if (present<0) return nullptr;
                if (!present) continue;
                Ref arguments(PyTuple_Pack(6,hall,key,offer.object,group,day_object,journey));
                Ref claimed(arguments.value ? mission_dispatch::claim(arguments.value) : nullptr);
                if (!claimed.value) return nullptr;
                if (claimed.value==Py_NotImplemented) {
                    Ref fallback(PyObject_CallMethod(hall,"_claim","OOOO",key,offer.object,group,day_object));
                    if (!fallback.value) return nullptr;
                    int accepted=PyObject_IsTrue(fallback.value);
                    if (accepted<0) return nullptr;
                    if (!attempt) first_claimed=accepted!=0;
                    if (accepted) break;
                } else {
                    int accepted=PyObject_IsTrue(claimed.value);
                    if (accepted<0) return nullptr;
                    if (accepted) {
                        if (!attempt) first_claimed=true;
                        break;
                    }
                }
            }
            ++steps;
        }
    }
    return PyLong_FromLong(steps);
}
}

static PyObject* py_mission_dispatch(PyObject*,PyObject* args) {
    try { return mission_batch::dispatch(args); }
    catch (const std::bad_alloc&) { return PyErr_NoMemory(); }
}
