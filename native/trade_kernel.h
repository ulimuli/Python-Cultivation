#pragma once
// Read-only trade decisions over compact settlement inputs. The Python ledger
// remains authoritative: overflow or an unsupported custom value requests the
// arbitrary-precision reference before any stock, coin or cargo is changed.
#include <algorithm>
#include <cmath>
#include <numeric>
#include <string_view>
#include <unordered_map>
#include <vector>

namespace trade_kernel {
struct Unsupported {};
struct Error {};
struct Ref {
    PyObject* p;
    explicit Ref(PyObject* value=nullptr):p(value) {
        if (!p && PyErr_Occurred()) throw Error();
    }
    ~Ref() { Py_XDECREF(p); }
    Ref(const Ref&)=delete;
    Ref& operator=(const Ref&)=delete;
    Ref(Ref&& other) noexcept:p(other.p) { other.p=nullptr; }
    PyObject* take() { PyObject* value=p; p=nullptr; return value; }
};
static PyObject* key(const char* name) {
    // Literal keys belong to this extension, so these views never outlive the
    // character arrays. Intern once rather than allocating a Unicode object
    // for every field of every good in the caravan's compact price batch.
    static const std::unordered_map<std::string_view,PyObject*> keys=[] {
        std::unordered_map<std::string_view,PyObject*> values;
        for(const char* field:{"goods","monthly_prices","demand","capacity","people","food_target","specialty",
              "population","market_city","__dict__","total","food","rank","rarity","category","value","amount","item"}){
            PyObject* value=PyUnicode_InternFromString(field);if(!value)throw Error();values.emplace(field,value);
        }
        return values;
    }();
    auto found=keys.find(name);
    if (found!=keys.end()) return found->second;
    PyErr_SetString(PyExc_KeyError,"Unknown compiled caravan field");throw Error();
}
static Ref attr(PyObject* value,const char* name) {
    return Ref(PyObject_GetAttr(value,key(name)));
}
static Ref call(PyObject* value,const char* name,I argument) {
    return Ref(PyObject_CallMethod(value,name,"L",static_cast<long long>(argument)));
}
static PyObject* item(PyObject* dict,const char* name) {
    if (!PyDict_CheckExact(dict)) throw Unsupported();
    PyObject* value=PyDict_GetItemWithError(dict,key(name));
    if (!value) { if (PyErr_Occurred()) throw Error(); throw Unsupported(); }
    return value;
}
static I number(PyObject* value) {
    I out;
    if (!integer(value,out)) {
        if (PyErr_Occurred()) throw Error();
        throw Unsupported();
    }
    return out;
}
static I checked_add(I a,I b) {
    I out;
    if (!add(a,b,out)) throw Unsupported();
    return out;
}
static I checked_mul(I a,I b) {
    I out;
    if (!mul(a,b,out)) throw Unsupported();
    return out;
}
static bool equals(PyObject* value,const char* text) {
    if (!PyUnicode_CheckExact(value)) throw Unsupported();
    int match=PyUnicode_CompareWithASCIIString(value,text);
    if (match==-1 && PyErr_Occurred()) throw Error();
    return match==0;
}
static I micros(PyObject* value) {
    if (!PyFloat_CheckExact(value) && !PyLong_CheckExact(value)) throw Unsupported();
    double raw=PyFloat_AsDouble(value)*1000000.0;
    if (PyErr_Occurred()) throw Error();
    // Unit prices are intentionally much smaller than a treasury. Restrict the
    // float/int boundary to the exactly integral part of binary64 arithmetic.
    if (!std::isfinite(raw) || raw<0 || raw>4503599627370495.0) throw Unsupported();
    return static_cast<I>(std::nearbyint(raw));
}

struct Context {
    Ref goods,book,demand;
    I capacity,people,food_target;
    bool city,has_population;
    PyObject* specialty;
    Ref specialty_ref;
    explicit Context(PyObject* market):goods(attr(market,"goods")),
        book(attr(market,"monthly_prices")),demand(book.p!=Py_None?PyDict_New():call(market,"demand",30).take()),capacity(0),people(3000),food_target(0),
        city(false),has_population(false),specialty(nullptr),
        specialty_ref(attr(market,"specialty")) {
        specialty=specialty_ref.p;
        if(book.p!=Py_None){
            capacity=number(item(book.p,"capacity"));people=number(item(book.p,"people"));return;
        }
        if (!PyDict_CheckExact(goods.p) || !PyDict_CheckExact(demand.p)) throw Unsupported();
        Ref cap=attr(market,"capacity"); capacity=number(cap.p);
        if (capacity<25) throw Unsupported();
        Ref population=attr(market,"population");
        int truth=PyObject_IsTrue(population.p);
        if (truth<0) throw Error();
        has_population=truth!=0;
        Ref dictionary=attr(market,"__dict__");
        PyObject* city_value=PyDict_GetItemString(dictionary.p,"market_city");
        if (city_value) {
            truth=PyObject_IsTrue(city_value); if (truth<0) throw Error(); city=truth!=0;
        }
        if (has_population) {
            Ref total=attr(population.p,"total"); people=number(total.p);
            Ref granary=attr(population.p,"food");
            Ref harvested(PyObject_CallMethod(population.p,"harvest",nullptr));
            I harvested_amount=number(harvested.p),food_amount=number(granary.p);
            if (people<0 || harvested_amount<0 || food_amount<0) throw Unsupported();
            I shortage=std::max<I>(0,checked_add(people,-harvested_amount));
            food_target=std::max(checked_mul(shortage,30),
                std::max<I>(0,checked_add(checked_mul(people,14),-food_amount)));
        }
        if (people<0) throw Unsupported();
    }
    I target(PyObject* name,PyObject* entry) const {
        I rank=number(item(entry,"rank"));
        if (rank<0 || rank>9) throw Unsupported();
        PyObject* rarity=item(entry,"rarity");
        I divisor=equals(rarity,"Common") ? 1 : equals(rarity,"Uncommon") ? 3 :
            equals(rarity,"Rare") ? 8 : 0;
        if (!divisor) throw Unsupported();
        I scale=10;
        for (I i=0;i<rank;++i) scale*=5;
        I baseline=std::max<I>(25,people/scale)/divisor;
        if (city) baseline=checked_mul(baseline,3);
        I demand_amount=0;
        if (has_population) {
            PyObject* required=PyDict_GetItemWithError(demand.p,name);
            if (!required && PyErr_Occurred()) throw Error();
            if (required) demand_amount=number(required);
            if (equals(name,"Normal Common Food path materials"))
                demand_amount=std::max(demand_amount,food_target);
        }
        return std::min(capacity,std::max<I>({25,baseline,demand_amount}));
    }
    Terms curve(PyObject* name,PyObject* entry,bool buying) const {
        if(book.p!=Py_None){
            PyObject* prices=item(book.p,"goods"),*row=PyDict_GetItemWithError(prices,name);
            if(!row){if(PyErr_Occurred())throw Error();throw Unsupported();}
            if(!PyList_Check(row)||PyList_GET_SIZE(row)!=3)throw Unsupported();
            I value=number(PyList_GET_ITEM(row,buying?1:0));
            if(buying)value=std::max<I>(1,checked_add(checked_mul(value,4),2)/5);
            return {0,1,-1,value,number(PyList_GET_ITEM(row,2))};
        }
        I value=micros(item(entry,"value"));
        int same=PyObject_RichCompareBool(item(entry,"category"),specialty,Py_EQ);
        if (same<0) throw Error();
        I numerator=checked_mul(checked_mul(value,same?9:11),buying?24:4);
        I denominator=buying?250:50; // buy multiplier .8; sell multiplier 1.
        I common=std::gcd(numerator,denominator);
        numerator/=common; denominator/=common;
        I target_amount=target(name,entry);
        I floor_price=std::max<I>(1,checked_add(checked_mul(18,numerator),
            checked_mul(20,denominator))/checked_mul(40,denominator));
        return {numerator,checked_mul(denominator,target_amount),
            checked_mul(51,target_amount)/40,floor_price,target_amount};
    }
};

static double price(I stock,const Terms& t) {
    I unit;
    if (stock>t.boundary) unit=t.floor_price;
    else {
        I raw=checked_mul(t.numerator,checked_add(checked_mul(3,t.target),
            -checked_mul(2,std::max<I>(0,stock))));
        unit=std::max<I>(1,checked_add(checked_mul(2,raw),t.denominator)/
            checked_mul(2,t.denominator));
    }
    // A six-decimal, bounded microstone price round-trips through money()
    // unchanged, including its conversion to an int when it is whole.
    if (unit>1000000000000LL) throw Unsupported();
    return static_cast<double>(unit)/1000000.0;
}

static PyObject* exports(PyObject* source,PyObject* target) {
    Context from(source),to(target);
    Ref result(PyDict_New());
    Py_ssize_t position=0;
    PyObject *name,*entry;
    while (PyDict_Next(from.goods.p,&position,&name,&entry)) {
        PyObject* destination=PyDict_GetItemWithError(to.goods.p,name);
        if (!destination) { if (PyErr_Occurred()) throw Error(); throw Unsupported(); }
        Terms source_curve=from.curve(name,entry,false);
        Terms destination_curve=to.curve(name,destination,false);
        I source_stock=number(item(entry,"amount"));
        I target_stock=number(item(destination,"amount"));
        if (source_stock<0 || target_stock<0) throw Unsupported();
        if (price(source_stock,source_curve)<price(target_stock,destination_curve)*.85) {
            Ref amount(PyLong_FromLongLong(destination_curve.target));
            if (PyDict_SetItem(result.p,name,amount.p)<0) throw Error();
        }
    }
    return result.take();
}
}

static PyObject* py_trade_exports(PyObject*,PyObject* args) {
    PyObject *source,*target;
    if (!PyArg_ParseTuple(args,"OO",&source,&target)) return nullptr;
    try { return trade_kernel::exports(source,target); }
    catch (const trade_kernel::Unsupported&) { return unsupported(); }
    catch (const trade_kernel::Error&) { return nullptr; }
    catch (const std::bad_alloc&) { return PyErr_NoMemory(); }
}

static PyObject* py_trade_profitable(PyObject*,PyObject* args) {
    PyObject *limit_,*source_,*destination_,*buy_,*sell_;
    double premium,freight;
    if (!PyArg_ParseTuple(args,"OOOOOdd",&limit_,&source_,&destination_,&buy_,&sell_,
                         &premium,&freight)) return nullptr;
    I limit,source,destination;
    Terms buy,sell;
    if (!integer(limit_,limit) || !integer(source_,source) || !integer(destination_,destination) ||
        !terms_from(buy_,buy) || !terms_from(sell_,sell) || limit<0 ||
        source<0 || destination<0 || !std::isfinite(premium) || !std::isfinite(freight))
        return unsupported();
    I low=0,high=limit;
    try {
        while (low<high) {
            I mid=low+(high-low)/2+(high-low)%2;
            double cost=trade_kernel::price(trade_kernel::checked_add(source,1-mid),buy);
            double value=trade_kernel::price(trade_kernel::checked_add(destination,mid-1),sell);
            if (value>=cost*premium+freight) low=mid;
            else high=mid-1;
        }
    } catch (const trade_kernel::Unsupported&) { return unsupported(); }
    return PyLong_FromLongLong(low);
}
