// Annual mortality over stable resident ranges, followed by the existing
// maturation/job allocators. No sampled people, omitted deaths or minted IDs.
#pragma once
namespace population_year {
using namespace economy_packet;
struct Row {
    Ref object,born,status,job,rank;
    I first,count,mortality,age,promoted=0;int action=0;
    Row(PyObject* value,cohort_fields::Slots& fields):object(hold(value)),born(fields.get(value,cohort_fields::Slots::BORN)),status(fields.get(value,cohort_fields::Slots::STATUS)),
        job(fields.get(value,cohort_fields::Slots::JOB)),rank(fields.get(value,cohort_fields::Slots::RANK)){}
};
static bool eq(PyObject* value,const char* text){return PyUnicode_CheckExact(value)&&PyUnicode_CompareWithASCIIString(value,text)==0;}
static PyObject* run(PyObject* population,PyObject* hunger_value){
    need(ordinary_methods(population,"VillagePopulation",{"_workers","_gu_jobs","_append","_annual_cohorts"}));
    I hunger=read_int(hunger_value),day=integer_attr(population,"day");need(hunger>=0&&hunger<=700);
    Ref source=attr(population,"cohorts"),carry=attr(population,"promotion_carry");
    Ref module(PyImport_ImportModule("population")),cls=attr(module.p,"Cohort");
    need(PyList_Check(source.p));std::vector<Row> rows;rows.reserve(PyList_GET_SIZE(source.p));
    using F=cohort_fields::Slots;F fields;fields.reset(PyList_GET_SIZE(source.p)?PyList_GET_ITEM(source.p,0):nullptr);
    I deaths=0,promotions[3]={0,integer_item(carry.p,"1"),integer_item(carry.p,"2")};
    Ref fertile(PyDict_New());
    for(Py_ssize_t i=0;i<PyList_GET_SIZE(source.p);++i){
        PyObject* object=PyList_GET_ITEM(source.p,i);need(reinterpret_cast<PyObject*>(Py_TYPE(object))==cls.p);
        rows.emplace_back(object,fields);auto& row=rows.back();
        I first=nonnegative(read_int(fields.get(object,F::FIRST).p)),count=nonnegative(read_int(fields.get(object,F::COUNT).p)),
            mortality=nonnegative(read_int(fields.get(object,F::MORTALITY).p)),born=read_int(row.born.p),rank=read_int(row.rank.p);
        need(born!=std::numeric_limits<I>::min());I elapsed=sum(day,-born);need(elapsed>=0);row.age=elapsed/360;
        I risk=row.age>=100?1000:row.age<5?12:row.age<55?4:std::min<I>(900,15+(row.age-55)*(row.age-55));
        I charge=sum(product(count,std::min<I>(1000,risk+hunger)),mortality),lost=std::min(count,charge/1000);
        row.mortality=charge%1000;row.first=sum(first,lost);row.count=count-lost;deaths=sum(deaths,lost);
        if(!row.count)continue;
        if(row.age>=18&&row.age<=39){
            I women=sum(row.first,row.count)/2-row.first/2;Ref value=number(women);add_counter(fertile.p,row.status.p,value.p);
        }
        if(eq(row.job.p,"Child")&&row.age>=15)row.action=1;
        else if(eq(row.job.p,"Academy student")&&row.age>15)row.action=2;
        else if(rank==0&&row.age>=65)row.action=3;
        else if(!hunger&&((row.age==25&&rank==1)||(row.age==40&&rank==2))){
            I amount=sum(product(row.count,rank==1?15:7),promotions[rank]);
            row.promoted=amount/100;promotions[rank]=amount%100;
        }
    }
    // All bounded arithmetic was checked before the first canonical mutation.
    Ref empty(PyList_New(0));set(population,"cohorts",empty.p);Ref output=attr(population,"cohorts");
    Ref workers=attr(population,"_workers"),gu_jobs=attr(population,"_gu_jobs"),append=attr(population,"_append"),retired(PyUnicode_InternFromString("Retired"));
    for(auto& row:rows){
        Ref first=number(row.first),count=number(row.count),mortality=number(row.mortality);
        fields.put(row.object.p,F::FIRST,first.p,true);fields.put(row.object.p,F::COUNT,count.p,true);fields.put(row.object.p,F::MORTALITY,mortality.p,true);
        if(!row.count)continue;
        if(row.action==1){Ref age=number(row.age);call(workers.p,{count.p,row.born.p,row.status.p,age.p,first.p});continue;}
        if(row.action==2){call(gu_jobs.p,{count.p,row.born.p,row.status.p,row.rank.p,first.p});continue;}
        if(row.action==3)fields.put(row.object.p,F::JOB,retired.p,true);
        if(row.promoted){
            Ref number_promoted=number(row.promoted),next_rank=number(read_int(row.rank.p)+1),start=number(row.first+row.count-row.promoted),remaining=number(row.count-row.promoted);
            call(append.p,{number_promoted.p,row.born.p,row.status.p,row.job.p,next_rank.p,start.p});fields.put(row.object.p,F::COUNT,remaining.p,true);
        }
        if(PyList_Append(output.p,row.object.p)<0)throw Error();
    }
    Ref first=number(promotions[1]),second=number(promotions[2]),lost=number(deaths);
    put(carry.p,"1",first.p);put(carry.p,"2",second.p);
    return PyTuple_Pack(2,lost.p,fertile.p);
}
}
static PyObject* py_population_year(PyObject*,PyObject* args){
    PyObject *population,*hunger;if(!PyArg_ParseTuple(args,"OO",&population,&hunger))return nullptr;
    try{return population_year::run(population,hunger);}
    catch(const economy_packet::Unsupported&){Py_RETURN_NOTIMPLEMENTED;}
    catch(const market_flow::Error&){return nullptr;}
    catch(const std::bad_alloc&){return PyErr_NoMemory();}
}
