// Isolated development harness; does not replace the game's loaded extension.
#define PyInit__simulation_native PyInit__simulation_native_probe_unused
#include "../simulation_native.cpp"
#undef PyInit__simulation_native
#include "roster_kernel.h"
#include "group_kernel.h"
#include "mission_copy.h"
#include "mission_dispatch.h"
#include "mission_watch.h"
#include "mission_batch.h"
#include "mission_refresh.h"

static PyMethodDef roster_probe_methods[] = {
    {"native_roster",py_roster,METH_VARARGS,"Exact population range roster."},
    {"pack_roster_cohorts",py_pack_roster_cohorts,METH_VARARGS,"Immutable demographic ranges."},
    {"native_group",py_group,METH_VARARGS,"Exact numeric NPC group."},
    {"native_group_ready",py_group_ready,METH_VARARGS,"Exact NPC group survival and eligibility."},
    {"mission_copy",py_mission_copy,METH_O,"Copy ordinary mission ledger data."},
    {"mission_claim",py_mission_claim,METH_VARARGS,"Exact physical NPC mission claim."},
    {"watch_offers",py_watch_offers,METH_VARARGS,"Exact fixed watch board slots."},
    {"mission_dispatch",py_mission_dispatch,METH_VARARGS,"Exact daily four-crew mission dispatch."},
    {"mission_refresh",py_mission_refresh,METH_VARARGS,"Exact typed village notice generation."},
    {nullptr,nullptr,0,nullptr}
};
static PyModuleDef roster_probe_module = {
    PyModuleDef_HEAD_INIT,"_roster_probe",nullptr,-1,roster_probe_methods
};
PyMODINIT_FUNC PyInit__roster_probe() { return PyModule_Create(&roster_probe_module); }
