#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include "scheduler.hpp"

using stepquarry::Scheduler;
constexpr char tag[] = "stepquarry.scheduler";
static void destroy(PyObject* capsule) {
    delete static_cast<Scheduler*>(PyCapsule_GetPointer(capsule, tag));
}

template<class F> static PyObject* checked(F f) noexcept {
    try { return f(); }
    catch (const std::bad_alloc&) { return PyErr_NoMemory(); }
    catch (const std::exception& e) {
        PyErr_SetString(PyExc_RuntimeError, e.what());
        return nullptr;
    }
}
static PyObject* create(PyObject*, PyObject* args) {
    int capacity, slots;
    if (!PyArg_ParseTuple(args, "ii", &capacity, &slots)) return nullptr;
    if (capacity <= 0 || slots <= 0) {
        PyErr_SetString(PyExc_ValueError, "limits must be positive");
        return nullptr;
    }
    return checked([&] {
        auto* queue = new Scheduler(capacity, slots);
        auto* obj = PyCapsule_New(queue, tag, destroy);
        if (!obj) delete queue;
        return obj;
    });
}
static PyObject* operate(PyObject*, PyObject* args) {
    PyObject* obj;
    int op, priority = 0;
    unsigned long long id = 0;
    if (!PyArg_ParseTuple(args, "Oi|Ki", &obj, &op, &id, &priority)) return nullptr;
    auto* queue = static_cast<Scheduler*>(PyCapsule_GetPointer(obj, tag));
    if (!queue) return nullptr;
    return checked([&]() -> PyObject* {
        switch (op) {
            case 0: queue->push(id, priority); break;
            case 1: return PyLong_FromUnsignedLongLong(queue->claim());
            case 2: queue->finish(id); break;
            case 3: queue->close(); break;
            default: throw std::invalid_argument("invalid operation");
        }
        Py_RETURN_NONE;
    });
}
static PyObject* decide(PyObject*, PyObject* args) {
    int state, unsafe, attempts, limit;
    if (!PyArg_ParseTuple(args, "ipii", &state, &unsafe, &attempts, &limit)) return nullptr;
    if (state < 0 || state > 4 || attempts < 0 || limit < 1) {
        PyErr_SetString(PyExc_ValueError, "invalid effect state");
        return nullptr;
    }
    constexpr const char* names[] = {"dispatch", "reuse", "review", "exhausted", "wait"};
    return PyUnicode_FromString(names[static_cast<int>(
        stepquarry::decide(state, unsafe, attempts, limit))]);
}
static PyMethodDef methods[] = {
    {"create", create, METH_VARARGS, "Create scheduler."},
    {"operate", operate, METH_VARARGS, "Push, claim, finish or close."},
    {"decide", decide, METH_VARARGS, "Select recovery action."},
    {nullptr, nullptr, 0, nullptr}
};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "_core", nullptr, -1, methods};
PyMODINIT_FUNC PyInit__core() { return PyModule_Create(&module); }
