// Copy ordinary persisted mission values without Python's generic dispatcher.
// Unsupported custom values request the original deepcopy path.
#pragma once
#include <unordered_map>

namespace mission_copy {
using roster_kernel::Ref;
struct Copier {
    std::unordered_map<PyObject*,PyObject*> memo;
    bool supported=true;

    PyObject* clone(PyObject* value) {
        auto previous=memo.find(value);
        if (previous != memo.end()) { Py_INCREF(previous->second); return previous->second; }
        if (value == Py_None || PyLong_CheckExact(value) || PyBool_Check(value) ||
            PyUnicode_CheckExact(value) || PyFloat_CheckExact(value) || PyBytes_CheckExact(value)) {
            Py_INCREF(value); return value;
        }
        const char* name=Py_TYPE(value)->tp_name;
        if (PyDict_CheckExact(value) || (PyDict_Check(value) && !std::strcmp(name,"_Offer"))) {
            Ref result(PyDict_New());
            if (!result.value) return nullptr;
            memo[value]=result.value;
            Py_ssize_t position=0; PyObject *key,*item;
            while (PyDict_Next(value,&position,&key,&item)) {
                Ref copy_key(clone(key)),copy_item(clone(item));
                if (!copy_key.value || !copy_item.value ||
                    PyDict_SetItem(result.value,copy_key.value,copy_item.value)<0) return nullptr;
            }
            Py_INCREF(result.value); return result.value;
        }
        if (PyList_CheckExact(value)) {
            Ref result(PyList_New(PyList_GET_SIZE(value)));
            if (!result.value) return nullptr;
            memo[value]=result.value;
            for (Py_ssize_t index=0;index<PyList_GET_SIZE(value);++index) {
                PyObject* item=clone(PyList_GET_ITEM(value,index));
                if (!item) return nullptr;
                PyList_SET_ITEM(result.value,index,item);
            }
            Py_INCREF(result.value); return result.value;
        }
        if (PyTuple_CheckExact(value)) {
            // Tuple cycles necessarily pass through another container; do not
            // expose a half-built tuple to such a cycle. Use deepcopy there.
            for (Py_ssize_t index=0;index<PyTuple_GET_SIZE(value);++index) {
                PyObject* item=PyTuple_GET_ITEM(value,index);
                if (!(item == Py_None || PyLong_CheckExact(item) || PyBool_Check(item) ||
                      PyUnicode_CheckExact(item) || PyFloat_CheckExact(item) || PyBytes_CheckExact(item))) {
                    supported=false; return nullptr;
                }
            }
            Py_INCREF(value); return value;
        }
        supported=false; return nullptr;
    }
};
}

static PyObject* py_mission_copy(PyObject*,PyObject* value) {
    try {
        mission_copy::Copier copier;
        PyObject* result=copier.clone(value);
        if (!result && !copier.supported && !PyErr_Occurred()) return unsupported();
        return result;
    } catch (const std::bad_alloc&) { return PyErr_NoMemory(); }
}
