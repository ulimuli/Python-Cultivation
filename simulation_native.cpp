// Exact integer price kernels. Overflow requests the arbitrary-precision Python
// path; it never wraps a population, quantity, purse or price.
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <cstdint>
#include <limits>

using I = int64_t;
static constexpr I HIGH = std::numeric_limits<I>::max();
static constexpr I LOW = std::numeric_limits<I>::min();

static bool add(I a, I b, I& out) {
    if ((b > 0 && a > HIGH-b) || (b < 0 && a < LOW-b)) return false;
    out = a+b; return true;
}
static bool mul(I a, I b, I& out) {
    if (!a || !b) { out = 0; return true; }
    if ((a == -1 && b == LOW) || (b == -1 && a == LOW)) return false;
    if (a > 0 ? (b > 0 ? a > HIGH/b : b < LOW/a)
              : (b > 0 ? a < LOW/b : a < HIGH/b)) return false;
    out = a*b; return true;
}
static void divmod_floor(I a, I m, I& q, I& r) {
    q = a/m; r = a%m;
    if (r < 0) { r += m; --q; }
}
static bool floor_sum(I n, I m, I a, I b, I& total) {
    if (n < 0 || m <= 0) return false;
    total = 0;
    while (true) {
        I q, part, term, top;
        divmod_floor(a,m,q,a);
        if (q) {
            I x = n, y = n-1;
            if (x%2 == 0) x /= 2; else y /= 2;
            if (!mul(x,y,part) || !mul(part,q,term) || !add(total,term,total)) return false;
        }
        divmod_floor(b,m,q,b);
        if (!mul(q,n,term) || !add(total,term,total)) return false;
        if (!mul(a,n,part) || !add(part,b,top)) return false;
        if (top < m) return true;
        n = top/m; b = top%m;
        I old = m; m = a; a = old;
    }
}

static bool integer(PyObject* object, I& value) {
    if (!PyLong_Check(object)) return false;
    int overflow = 0;
    value = PyLong_AsLongLongAndOverflow(object,&overflow);
    return !overflow && !PyErr_Occurred();
}
static PyObject* unsupported() { Py_RETURN_NOTIMPLEMENTED; }

static PyObject* py_floor_sum(PyObject*, PyObject* args) {
    PyObject *n_, *m_, *a_, *b_;
    if (!PyArg_ParseTuple(args,"OOOO",&n_,&m_,&a_,&b_)) return nullptr;
    I n,m,a,b,result;
    if (!integer(n_,n) || !integer(m_,m) || !integer(a_,a) || !integer(b_,b)) return unsupported();
    bool ok;
    Py_BEGIN_ALLOW_THREADS
    ok = floor_sum(n,m,a,b,result);
    Py_END_ALLOW_THREADS
    if (!ok) return unsupported();
    return PyLong_FromLongLong(result);
}

struct Terms { I numerator, denominator, boundary, floor_price, target; };
static bool terms_from(PyObject* value, Terms& t) {
    if (!PyTuple_Check(value) || PyTuple_GET_SIZE(value) != 5) return false;
    I* fields[] = {&t.numerator,&t.denominator,&t.boundary,&t.floor_price,&t.target};
    for (int i=0;i<5;++i) if (!integer(PyTuple_GET_ITEM(value,i),*fields[i])) return false;
    return t.numerator >= 0 && t.denominator > 0 && t.boundary >= -1 && t.floor_price >= 0 && t.target > 0;
}
static bool quote(I count, I stock, bool buying, const Terms& t, I& result) {
    if (count <= 0) { result = 0; return true; }
    if(t.boundary==-1)return mul(count,t.floor_price,result);
    if (stock < 0) return false;
    I linear, fixed, current;
    if (buying) {
        fixed = stock > t.boundary ? (count < stock-t.boundary ? count : stock-t.boundary) : 0;
        current = stock-fixed; linear = count-fixed;
    } else {
        I available = 0;
        if (t.boundary >= stock && !add(t.boundary-stock,1,available)) return false;
        linear = count < available ? count : available;
        fixed = count-linear; current = stock;
    }
    if (!mul(fixed,t.floor_price,result)) return false;
    if (!linear) return true;
    I three, twice, difference, slope, intercept, denominator, sum;
    if (!mul(3,t.target,three) || !mul(2,current,twice) || !add(three,-twice,difference) ||
        !mul(2,t.numerator,twice) || !mul(twice,difference,intercept) ||
        !add(intercept,t.denominator,intercept) || !mul(buying ? 4 : -4,t.numerator,slope) ||
        !mul(2,t.denominator,denominator) || !floor_sum(linear,denominator,slope,intercept,sum) ||
        !add(result,sum,result)) return false;
    return true;
}
static PyObject* py_quote(PyObject*, PyObject* args) {
    PyObject *count_, *stock_, *terms_; int buying;
    if (!PyArg_ParseTuple(args,"OOpO",&count_,&stock_,&buying,&terms_)) return nullptr;
    I count,stock,result; Terms t;
    if (!integer(count_,count) || !integer(stock_,stock) || !terms_from(terms_,t)) return unsupported();
    bool ok;
    Py_BEGIN_ALLOW_THREADS
    ok = quote(count,stock,buying,t,result);
    Py_END_ALLOW_THREADS
    if (!ok) return unsupported();
    return PyLong_FromLongLong(result);
}
static PyObject* py_affordable(PyObject*, PyObject* args) {
    PyObject *limit_, *stock_, *budget_, *terms_; int buying;
    if (!PyArg_ParseTuple(args,"OOOpO",&limit_,&stock_,&budget_,&buying,&terms_)) return nullptr;
    I limit,stock,budget; Terms t;
    if (!integer(limit_,limit) || !integer(stock_,stock) || !integer(budget_,budget) ||
        !terms_from(terms_,t) || limit < 0 || budget < 0) return unsupported();
    I low = 0, high = limit, cost = 0; bool ok = true;
    Py_BEGIN_ALLOW_THREADS
    ok = quote(limit,stock,buying,t,cost);
    if (ok && cost <= budget) low = limit;
    while (ok && low < high) {
        I mid = low+(high-low)/2+(high-low)%2;
        if (!quote(mid,stock,buying,t,cost)) { ok = false; break; }
        if (cost <= budget) low = mid; else high = mid-1;
    }
    if (ok) ok = quote(low,stock,buying,t,cost);
    Py_END_ALLOW_THREADS
    if (!ok) return unsupported();
    return Py_BuildValue("LL",static_cast<long long>(low),static_cast<long long>(cost));
}
#include "native/economy_kernel.h"
#include "native/cohort_slots.h"
#include "native/roster_kernel.h"
#include "native/group_kernel.h"
#include "native/mission_copy.h"
#include "native/mission_dispatch.h"
#include "native/mission_batch.h"
#include "native/mission_refresh.h"
#include "native/mission_watch.h"
#include "native/population_flow.h"
#include "native/gu_feed_kernel.h"
#include "native/gu_compact.h"
#include "native/gu_index.h"
#include "native/gu_reconcile.h"
#include "native/workforce_kernel.h"
#include "native/span_labor.h"
#include "native/settlement_span.h"
#include "native/cargo_feed.h"
#include "native/monthly_prices.h"
#include "native/shop_kernel.h"
#include "native/shop_births.h"
#include "native/population_index.h"
#include "native/population_year.h"
#include "native/trade_kernel.h"
#include "native/monthly_trade.h"
#include "native/mission_events.h"

static PyMethodDef methods[] = {
    {"monthly_return_buy",py_monthly_return_buy,METH_VARARGS,"Exact ordered finite monthly-price caravan return purchases."},
    {"population_year",py_population_year,METH_VARARGS,"Exact annual mortality, promotion and maturation over all resident ranges."},
    {"population_index",py_population_index,METH_VARARGS,"Rebuild exact demographic and eligibility counters in one range sweep."},
    {"population_indexes",py_population_indexes,METH_VARARGS,"One-pass demographic, roster and workforce indexes."},
    {"bind_cohort_owners",py_bind_cohort_owners,METH_VARARGS,"Attach tracked range owners without redundant descriptor writes."},
    {"monthly_price_book",py_monthly_price_book,METH_VARARGS,"Build fixed monthly resource prices from the economic snapshot."},
    {"cargo_feed",py_cargo_feed,METH_VARARGS,"Exact daily convoy Gu meals and starvation."},
    {"intersect_gu_ranges",py_intersect_gu_ranges,METH_VARARGS,"Exact ownership intersections with living demographic ranges."},
    {"ensure_gu_materials",py_ensure_gu_materials,METH_VARARGS,"Ensure one independent material entry per distinct owned Gu specification."},
    {"reindex_gu",py_reindex_gu,METH_VARARGS,"Build structural ownership, availability and shared feeding indexes in one pass."},
    {"settlement_span",py_settlement_span,METH_VARARGS,"Exact intramonth production, Gu/shop meals, hunger and deaths."},
    {"compact_gu_bands",py_compact_gu_bands,METH_O,"Compact identical owner ranges without advancing simulation."},
    {"floor_sum",py_floor_sum,METH_VARARGS,"Exact bounded integer floor sum, or NotImplemented on overflow."},
    {"dynamic_quote",py_quote,METH_VARARGS,"Exact bounded marginal quote."},
    {"affordable",py_affordable,METH_VARARGS,"Maximum affordable marginal quantity and integer payment."},
    {"native_roster",py_roster,METH_VARARGS,"Exact eligible five-resident bucket intervals."},
    {"pack_roster_cohorts",py_pack_roster_cohorts,METH_VARARGS,"Revision-bound immutable demographic geometry."},
    {"payroll_jobs",py_payroll_jobs,METH_VARARGS,"Exact paid workforce by rank/job, excluding slaves and unavailable Gu."},
    {"market_day",py_market_day,METH_VARARGS,"Exact funded daily production, wages, feeding and household transactions."},
    {"market_advance",py_market_advance,METH_VARARGS,"Complete regional market day over maintained population and Gu indexes."},
    {"market_packet",py_market_packet,METH_VARARGS,"Atomic typed regional day with exact bounded transactions."},
    {"market_quiet",py_market_quiet,METH_VARARGS,"Advance a certified prepaid economic interval exactly."},
    {"packet_money",py_packet_money,METH_VARARGS,"Reference-compatible bounded six-decimal currency rounding."},
    {"resident_gu_feed",py_resident_gu_feed,METH_VARARGS,"Atomic bounded partial Gu meals and owner-range splits."},
    {"native_group",py_group,METH_VARARGS,"Bounded NPC group records from packed population geometry."},
    {"native_group_ready",py_group_ready,METH_VARARGS,"Check living mission members and their primary Gu."},
    {"mission_copy",py_mission_copy,METH_O,"Copy persisted mission values without Python dispatcher overhead."},
    {"mission_claim",py_mission_claim,METH_VARARGS,"Exact funded physical NPC mission claim transition."},
    {"mission_dispatch",py_mission_dispatch,METH_VARARGS,"Ordered batch dispatch of all daily NPC crews."},
    {"watch_offers",py_watch_offers,METH_VARARGS,"Build clan watch offers with reference-compatible deterministic ordering."},
    {"mission_refresh",py_mission_refresh,METH_VARARGS,"Refresh exact non-watch notices from current local assets."},
    {"task_ids",py_task_ids,METH_VARARGS,"Read complete mission member IDs without editable task records."},
    {"task_offer_ids",py_task_offer_ids,METH_O,"Read occupied notice IDs from current mission records."},
    {"task_info",py_task_info,METH_O,"Inspect whether a mission retains its native representation."},
    {"mission_work",py_mission_work,METH_VARARGS,"Resolve packed physical mission work at its exact event."},
    {"mission_finish",py_mission_finish,METH_VARARGS,"Resolve packed mission reports and finite reward transfers."},
    {"shop_feed",py_shop_feed,METH_VARARGS,"Exact sparse Gu-shop food, hunger and death settlement."},
    {"shop_births",py_shop_births,METH_VARARGS,"Atomic bounded resource-driven individual Gu birth distribution."},
    {"pack_workforce_cohorts",py_pack_workforce_cohorts,METH_O,"Maintain immutable demographic job geometry."},
    {"active_jobs",py_active_jobs,METH_VARARGS,"All rank thresholds of equipped workers in one exact interval sweep."},
    {"trade_exports",py_trade_exports,METH_VARARGS,"Read-only bounded export prices and stock decisions."},
    {"trade_profitable",py_trade_profitable,METH_VARARGS,"Exact bounded profitable trade quantity."},
    {nullptr,nullptr,0,nullptr}
};
#ifndef SIMULATION_MODULE_NAME
#define SIMULATION_MODULE_NAME "_simulation_native"
#endif
static PyModuleDef module = {PyModuleDef_HEAD_INIT,SIMULATION_MODULE_NAME,nullptr,-1,methods};
PyMODINIT_FUNC PyInit__simulation_native() {
    PyObject* result=PyModule_Create(&module);
    if(!result)return nullptr;
    // The one lazily created heap type must exist before settlement workers
    // can read native mission records. Worker-owned ledgers never share writes.
    if(!mission_state::ensure_type()){Py_DECREF(result);return nullptr;}
    try{market_flow::field("goods");trade_kernel::key("goods");}catch(...){Py_DECREF(result);return nullptr;}
#ifdef Py_GIL_DISABLED
    PyUnstable_Module_SetGIL(result,Py_MOD_GIL_NOT_USED);
#endif
#ifdef SIMULATION_SOURCE_HASH
    if(result&&PyModule_AddStringConstant(result,"_source_hash",SIMULATION_SOURCE_HASH)<0){Py_DECREF(result);return nullptr;}
#endif
    return result;
}
