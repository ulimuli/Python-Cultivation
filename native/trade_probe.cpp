// Isolated trade-kernel verification without replacing the game's extension.
#define PyInit__simulation_native PyInit__simulation_native_trade_probe_unused
#include "../simulation_native.cpp"
#undef PyInit__simulation_native
#include "trade_kernel.h"

static PyMethodDef trade_probe_methods[] = {
    {"trade_exports",py_trade_exports,METH_VARARGS,"Exact batched profitable export reserves."},
    {"trade_profitable",py_trade_profitable,METH_VARARGS,"Exact last profitable marginal unit."},
    {nullptr,nullptr,0,nullptr}
};
static PyModuleDef trade_probe_module = {
    PyModuleDef_HEAD_INIT,"_trade_probe",nullptr,-1,trade_probe_methods
};
PyMODINIT_FUNC PyInit__trade_probe() { return PyModule_Create(&trade_probe_module); }
