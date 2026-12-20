// Rebuild demographic counters in one pass over exact resident ID ranges.
// The result contains no future state and never enumerates represented people.
#pragma once
namespace population_index {
using namespace economy_packet;
static PyObject* run(PyObject* cohorts,PyObject* offices,PyObject* day_value,bool joint=false){
    I day=read_int(day_value);need(day>=0);
    Ref rows(PySequence_Fast(cohorts,"Cohorts must be a sequence"));
    Ref starts(PyList_New(0)),ends(PyList_New(0)),jobs(PyDict_New()),ranks(PyDict_New()),
        statuses(PyDict_New()),by_rank(PyDict_New()),holders(PyDict_New());
    I total=0,eligible=0,awakened=0,expires=std::numeric_limits<I>::max(),previous=-1;
    cohort_fields::Slots fields;fields.reset(PySequence_Fast_GET_SIZE(rows.p)?PySequence_Fast_GET_ITEM(rows.p,0):nullptr);
    std::vector<std::pair<Ref,Ref>> office_rows;
    std::unique_ptr<std::vector<roster_kernel::Cohort>> roster;
    std::unique_ptr<workforce_kernel::Geometry> workforce;
    I geometry_end=0;
    if(joint){
        need(PyDict_CheckExact(offices));PyObject *key,*value;Py_ssize_t at=0;
        while(PyDict_Next(offices,&at,&key,&value))need(PyUnicode_CheckExact(key));
        roster=std::make_unique<std::vector<roster_kernel::Cohort>>();
        workforce=std::make_unique<workforce_kernel::Geometry>();
        roster->reserve(PySequence_Fast_GET_SIZE(rows.p));workforce->cohorts.reserve(PySequence_Fast_GET_SIZE(rows.p));
    }
    for(Py_ssize_t i=0;i<PySequence_Fast_GET_SIZE(rows.p);++i){
        PyObject* row=PySequence_Fast_GET_ITEM(rows.p,i);
        if(joint)need(fields.matches(row));
        using F=cohort_fields::Slots;
        Ref first=fields.get(row,F::FIRST),count=fields.get(row,F::COUNT),born=fields.get(row,F::BORN),
            job=fields.get(row,F::JOB),rank=fields.get(row,F::RANK),status=fields.get(row,F::STATUS);
        if(joint)need(PyLong_CheckExact(first.p)&&PyLong_CheckExact(count.p)&&PyLong_CheckExact(born.p)&&
                      PyLong_CheckExact(rank.p)&&PyUnicode_CheckExact(job.p)&&PyUnicode_CheckExact(status.p));
        I start=nonnegative(read_int(first.p)),n=nonnegative(read_int(count.p)),birth=read_int(born.p),r=nonnegative(read_int(rank.p));
        need(start>=previous&&n>0);previous=start;
        total=sum(total,n);Ref end=number(total);
        if(PyList_Append(starts.p,first.p)<0||PyList_Append(ends.p,end.p)<0)throw Error();
        add_counter(jobs.p,job.p,count.p);add_counter(ranks.p,rank.p,count.p);add_counter(statuses.p,status.p,count.p);
        PyObject* ranked=PyDict_GetItemWithError(by_rank.p,rank.p);if(!ranked&&PyErr_Occurred())throw Error();
        if(!ranked){Ref value(PyDict_New());put_index(by_rank.p,rank.p,value.p);ranked=PyDict_GetItemWithError(by_rank.p,rank.p);}
        add_counter(ranked,job.p,count.p);
        int office=PySequence_Contains(offices,job.p);if(office<0)throw Error();
        if(office)office_rows.emplace_back(hold(job.p),hold(first.p));
        if(joint){
            need(start>=geometry_end);geometry_end=sum(start,n);
            auto is=[&](const char* name){return PyUnicode_CompareWithASCIIString(job.p,name)==0;};
            bool child=is("Child"),retired=is("Retired");
            roster->push_back({start,geometry_end,birth,r,office||child||retired||is("Academy student"),
                               is("Servant"),is("Gu guard"),is("Gu farmer")||is("Resource keeper")||is("Gu artisan")});
            bool paid=PyUnicode_CompareWithASCIIString(status.p,"Clansman")==0&&!child&&!retired;
            workforce->cohorts.push_back({start,geometry_end,r,Py_NewRef(job.p),paid});
        }
        if(PyUnicode_CheckExact(status.p)&&PyUnicode_CompareWithASCIIString(status.p,"Clansman")==0){
            I birthday=sum(birth,15*360);
            if(birthday<=day)eligible=sum(eligible,n);else expires=std::min(expires,birthday);
            if(r)awakened=sum(awakened,n);
        }
    }
    // Match both the earliest duplicate holder and reversed insertion order of
    // the Python reference, including temporarily edited duplicate offices.
    for(auto it=office_rows.rbegin();it!=office_rows.rend();++it)put_index(holders.p,it->first.p,it->second.p);
    Ref count=number(total),eligible_value=number(eligible),awakened_value=number(awakened),
        expiration(expires==std::numeric_limits<I>::max()?PyFloat_FromDouble(INFINITY):PyLong_FromLongLong(expires));
    if(joint){
        Ref packed_roster(PyCapsule_New(roster.get(),roster_kernel::cohort_capsule,roster_kernel::release_cohorts));
        if(!packed_roster.p)throw Error();roster.release();
        Ref packed_workforce(PyCapsule_New(workforce.get(),workforce_kernel::capsule_name,workforce_kernel::destroy));
        if(!packed_workforce.p)throw Error();workforce.release();
        return PyTuple_Pack(13,starts.p,ends.p,jobs.p,ranks.p,statuses.p,by_rank.p,holders.p,
            count.p,eligible_value.p,awakened_value.p,expiration.p,packed_roster.p,packed_workforce.p);
    }
    return PyTuple_Pack(11,starts.p,ends.p,jobs.p,ranks.p,statuses.p,by_rank.p,holders.p,
        count.p,eligible_value.p,awakened_value.p,expiration.p);
}
}
static PyObject* py_population_index(PyObject*,PyObject* args){
    PyObject *cohorts,*offices,*day;if(!PyArg_ParseTuple(args,"OOO",&cohorts,&offices,&day))return nullptr;
    try{return population_index::run(cohorts,offices,day);}
    catch(const economy_packet::Unsupported&){Py_RETURN_NOTIMPLEMENTED;}
    catch(const market_flow::Error&){return nullptr;}
    catch(const std::bad_alloc&){return PyErr_NoMemory();}
}
static PyObject* py_population_indexes(PyObject*,PyObject* args){
    PyObject *cohorts,*offices,*day;if(!PyArg_ParseTuple(args,"OOO",&cohorts,&offices,&day))return nullptr;
    try{return population_index::run(cohorts,offices,day,true);}
    catch(const economy_packet::Unsupported&){Py_RETURN_NOTIMPLEMENTED;}
    catch(const market_flow::Error&){return nullptr;}
    catch(const std::bad_alloc&){return PyErr_NoMemory();}
}
static PyObject* py_bind_cohort_owners(PyObject*,PyObject* args){
    PyObject *rows,*owner;if(!PyArg_ParseTuple(args,"OO",&rows,&owner))return nullptr;
    if(!PyList_Check(rows)||!PyWeakref_CheckRef(owner))Py_RETURN_NOTIMPLEMENTED;
    try{
        object_fields::Slots<1> fields("Cohort",{"_owner"});
        fields.reset(PyList_GET_SIZE(rows)?PyList_GET_ITEM(rows,0):nullptr);
        for(Py_ssize_t i=0;i<PyList_GET_SIZE(rows);++i)if(!fields.matches(PyList_GET_ITEM(rows,i)))Py_RETURN_NOTIMPLEMENTED;
        market_flow::Ref row_keep;
        for(Py_ssize_t i=0;i<PyList_GET_SIZE(rows);++i){
            row_keep=market_flow::hold(PyList_GET_ITEM(rows,i));PyObject* row=row_keep.p;
            if(fields.matches(row)){
                PyObject* current=*reinterpret_cast<PyObject**>(reinterpret_cast<char*>(row)+fields.members[0]->offset);
                if(current==owner)continue;
            }
            // Match object.__setattr__, including a descriptor installed by a
            // finalizer during an earlier assignment in this same batch.
            fields.put(row,0,owner,true);
        }
        Py_RETURN_NONE;
    }catch(const market_flow::Error&){return nullptr;}
    catch(const std::bad_alloc&){return PyErr_NoMemory();}
}
