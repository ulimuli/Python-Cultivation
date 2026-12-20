// Persistent native mission records. A record's simulation state is current
// immediately; only its editable Python representation is created on demand.
#pragma once
#include <array>
#include <memory>
#include <string_view>
#include <unordered_map>
#include <unordered_set>
#include "mission_copy.h"

namespace mission_state {
using roster_kernel::Ref;

struct Tree {
    enum Kind { scalar,list,tuple,dict } kind=scalar;
    PyObject* value=nullptr;
    bool snapshot_dictionary=false;
    std::vector<PyObject*> keys;
    std::vector<Tree> children;
    mutable std::vector<Tree> field_views;
    mutable std::vector<PyObject*> field_sources; // Borrowed from the private snapshot.
    Tree()=default;
    Tree(const Tree&)=delete;
    Tree& operator=(const Tree&)=delete;
    Tree(Tree&& other) noexcept:kind(other.kind),value(other.value),snapshot_dictionary(other.snapshot_dictionary),
        keys(std::move(other.keys)),children(std::move(other.children)),field_views(std::move(other.field_views)),
        field_sources(std::move(other.field_sources)) {
        other.value=nullptr;
    }
    Tree& operator=(Tree&& other) noexcept {
        if (this==&other)return *this;
        Py_XDECREF(value);
        for (PyObject* key:keys)Py_DECREF(key);
        kind=other.kind;value=other.value;other.value=nullptr;snapshot_dictionary=other.snapshot_dictionary;
        keys=std::move(other.keys);children=std::move(other.children);field_views=std::move(other.field_views);
        field_sources=std::move(other.field_sources);
        return *this;
    }
    Tree* operator->(){return this;}
    const Tree* operator->()const{return this;}
    Tree* get(){return this;}
    const Tree* get()const{return this;}
    ~Tree() { Py_XDECREF(value); for (PyObject* key:keys) Py_DECREF(key); }
    static bool supported(PyObject* source,std::unordered_set<PyObject*>& seen,size_t depth=0) {
        if (depth>64)return false;
        if (source==Py_None || PyBool_Check(source) || PyLong_CheckExact(source) ||
            PyFloat_CheckExact(source) || PyUnicode_CheckExact(source) || PyBytes_CheckExact(source))return true;
        bool mapping=PyDict_CheckExact(source)||(PyDict_Check(source)&&!std::strcmp(Py_TYPE(source)->tp_name,"_Offer"));
        if ((!mapping&&!PyList_CheckExact(source)&&!PyTuple_CheckExact(source))||!seen.insert(source).second)return false;
        if (mapping) {
            Py_ssize_t at=0;PyObject *key,*item;
            while(PyDict_Next(source,&at,&key,&item))
                if (!PyUnicode_CheckExact(key)||!supported(item,seen,depth+1))return false;
        }else{
            Py_ssize_t count=PyList_CheckExact(source)?PyList_GET_SIZE(source):PyTuple_GET_SIZE(source);
            for(Py_ssize_t i=0;i<count;++i)
                if(!supported(PyList_CheckExact(source)?PyList_GET_ITEM(source,i):PyTuple_GET_ITEM(source,i),seen,depth+1))return false;
        }
        return true;
    }
    bool capture_snapshot(PyObject* source,std::unordered_set<PyObject*>& seen) {
        if (!PyDict_Check(source)||!supported(source,seen))return false;
        mission_copy::Copier copier;
        value=copier.clone(source);
        if (!value)return false;
        kind=dict;snapshot_dictionary=true;
        // Reserve once so previously returned scalar views remain stable.
        field_views.reserve(PyDict_Size(value));
        field_sources.reserve(PyDict_Size(value));
        return true;
    }
    bool capture(PyObject* source,std::unordered_set<PyObject*>& seen,size_t depth=0) {
        // Generated notices are shallow. Deep custom extensions use Python's
        // recursion-checked deepcopy path before any assets are committed.
        if (depth>64) return false;
        if (source==Py_None || PyBool_Check(source) || PyLong_CheckExact(source) ||
            PyFloat_CheckExact(source) || PyUnicode_CheckExact(source) || PyBytes_CheckExact(source)) {
            value=Py_NewRef(source); return true;
        }
        const char* name=Py_TYPE(source)->tp_name;
        bool mapping=PyDict_CheckExact(source) || (PyDict_Check(source) && !std::strcmp(name,"_Offer"));
        if (!mapping && !PyList_CheckExact(source) && !PyTuple_CheckExact(source)) return false;
        // Unusual aliased/cyclic offer extensions keep the original deepcopy
        // implementation; ordinary generated notices are trees.
        if (!seen.insert(source).second) return false;
        kind=mapping ? dict : PyList_CheckExact(source) ? list : tuple;
        if (mapping) {
            Py_ssize_t position=0; PyObject *key,*item;
            children.reserve(PyDict_Size(source)); keys.reserve(PyDict_Size(source));
            while (PyDict_Next(source,&position,&key,&item)) {
                if (!PyUnicode_CheckExact(key)) return false;
                Tree child;
                if (!child.capture(item,seen,depth+1)) return false;
                keys.push_back(Py_NewRef(key)); children.push_back(std::move(child));
            }
        } else {
            Py_ssize_t size=kind==list ? PyList_GET_SIZE(source) : PyTuple_GET_SIZE(source);
            children.reserve(size);
            for (Py_ssize_t i=0;i<size;++i) {
                Tree child;
                PyObject* item=kind==list ? PyList_GET_ITEM(source,i) : PyTuple_GET_ITEM(source,i);
                if (!child.capture(item,seen,depth+1)) return false;
                children.push_back(std::move(child));
            }
        }
        return true;
    }
    PyObject* python() const {
        if (snapshot_dictionary) {
            mission_copy::Copier copier;
            return copier.clone(value);
        }
        if (kind==scalar) return Py_NewRef(value);
        if (kind==dict) {
            Ref result(PyDict_New());
            if (!result.value) return nullptr;
            for (size_t i=0;i<children.size();++i) {
                Ref item(children[i]->python());
                if (!item.value || PyDict_SetItem(result.value,keys[i],item.value)<0) return nullptr;
            }
            return Py_NewRef(result.value);
        }
        Ref result(kind==list ? PyList_New(children.size()) : PyTuple_New(children.size()));
        if (!result.value) return nullptr;
        for (size_t i=0;i<children.size();++i) {
            PyObject* item=children[i]->python();
            if (!item) return nullptr;
            if (kind==list) PyList_SET_ITEM(result.value,i,item); else PyTuple_SET_ITEM(result.value,i,item);
        }
        return Py_NewRef(result.value);
    }
    const Tree* field(const char* wanted) const {
        if (kind!=dict) return nullptr;
        if (snapshot_dictionary) {
            PyObject* item=PyDict_GetItemString(value,wanted);
            if (!item)return nullptr;
            for(size_t i=0;i<field_sources.size();++i)if(field_sources[i]==item)return &field_views[i];
            Tree view;
            std::unordered_set<PyObject*> seen;
            if(!view.capture(item,seen))return nullptr;
            field_views.push_back(std::move(view));
            field_sources.push_back(item);
            return &field_views.back();
        }
        for (size_t i=0;i<keys.size();++i)
            if (PyUnicode_CompareWithASCIIString(keys[i],wanted)==0) return children[i].get();
        return nullptr;
    }
    int traverse(visitproc visit,void* arg) const {
        Py_VISIT(value);
        for (PyObject* key:keys) Py_VISIT(key);
        for (const auto& child:children) { int code=child->traverse(visit,arg); if (code) return code; }
        for (const auto& child:field_views) { int code=child.traverse(visit,arg); if (code) return code; }
        return 0;
    }
};

struct Task {
    PyObject *group=nullptr,*kind=nullptr,*job=nullptr,*escrow=nullptr,*route=nullptr;
    I cargo=0,start_day=0,finish_day=0,deadline=0,start_at=0,work_start=0,work_end=0,return_at=0;
    std::array<I,5> members{};
    std::array<unsigned char,5> roles{};
    size_t count=0;
    bool physical=false,work_done=false,work_success=false;
    Tree offer,materials;
    ~Task() { Py_XDECREF(group); Py_XDECREF(kind); Py_XDECREF(job); Py_XDECREF(escrow); Py_XDECREF(route); }
};
struct Object { PyObject_HEAD Task* task; PyObject* editable; };
static PyTypeObject* task_type=nullptr;
static const char* role_names[]={"leader","frontline","scout","support","defense"};
static const char* field_names[]={"group","kind","job","members","escrow","cargo","materials","offer","roles",
    "start_day","finish_day","deadline","route","local_mission_version","layout_version","start_at",
    "work_start","work_end","return_at","work_done","work_success"};
static constexpr size_t base_fields=13,all_fields=21;
static int field_id(PyObject* key) {
    if (!PyUnicode_Check(key)) return -1;
    Py_ssize_t length; const char* text=PyUnicode_AsUTF8AndSize(key,&length);
    if (!text) return -2;
    static const std::unordered_map<std::string_view,int> index=[] {
        std::unordered_map<std::string_view,int> result;
        for (int i=0;i<static_cast<int>(all_fields);++i) result.emplace(field_names[i],i);
        return result;
    }();
    auto found=index.find(std::string_view(text,length));
    return found==index.end() ? -1 : found->second;
}
static bool exact(PyObject* object) { return task_type && Py_TYPE(object)==task_type; }
static Task* packed(PyObject* object) {
    return exact(object) && !reinterpret_cast<Object*>(object)->editable ? reinterpret_cast<Object*>(object)->task : nullptr;
}
static PyObject* field(const Task& task,int id) {
    switch(id) {
        case 0:return Py_NewRef(task.group); case 1:return Py_NewRef(task.kind); case 2:return Py_NewRef(task.job);
        case 3: {
            Ref ids(PyList_New(task.count)); if (!ids.value) return nullptr;
            for (size_t i=0;i<task.count;++i) {
                PyObject* value=PyLong_FromLongLong(task.members[i]); if (!value) return nullptr;
                PyList_SET_ITEM(ids.value,i,value);
            }
            return Py_NewRef(ids.value);
        }
        case 4:return Py_NewRef(task.escrow); case 5:return PyLong_FromLongLong(task.cargo);
        case 6:return task.materials.python(); case 7:return task.offer.python();
        case 8: {
            Ref roles(PyDict_New()); if (!roles.value) return nullptr;
            for (size_t i=0;i<task.count;++i) {
                Ref serial(PyUnicode_FromFormat("%lld",static_cast<long long>(task.members[i])));
                Ref role(PyUnicode_FromString(role_names[task.roles[i]]));
                if (!serial.value || !role.value || PyDict_SetItem(roles.value,serial.value,role.value)<0) return nullptr;
            }
            return Py_NewRef(roles.value);
        }
        case 9:return PyLong_FromLongLong(task.start_day); case 10:return PyLong_FromLongLong(task.finish_day);
        case 11:return PyLong_FromLongLong(task.deadline); case 12:return Py_NewRef(task.route);
        case 13:return PyLong_FromLong(1); case 14:return PyLong_FromLong(3);
        case 15:return PyLong_FromLongLong(task.start_at); case 16:return PyLong_FromLongLong(task.work_start);
        case 17:return PyLong_FromLongLong(task.work_end); case 18:return PyLong_FromLongLong(task.return_at);
        case 19:return Py_NewRef(task.work_done ? Py_True : Py_False);
        case 20:return Py_NewRef(task.work_success ? Py_True : Py_False);
    }
    return nullptr;
}
static PyObject* snapshot(Object* self) {
    if (self->editable) {
        Ref copy_module(PyImport_ImportModule("copy"));
        if (!copy_module.value) return nullptr;
        return PyObject_CallMethod(copy_module.value,"deepcopy","O",self->editable);
    }
    Ref result(PyDict_New());
    if (!result.value) return nullptr;
    size_t fields=self->task->physical ? all_fields : base_fields;
    for (size_t i=0;i<fields;++i) {
        Ref value(field(*self->task,static_cast<int>(i)));
        if (!value.value || PyDict_SetItemString(result.value,field_names[i],value.value)<0) return nullptr;
    }
    return Py_NewRef(result.value);
}
static bool materialize(Object* self) {
    if (!self->editable) self->editable=snapshot(self);
    return self->editable!=nullptr;
}
static PyObject* subscript(PyObject* object,PyObject* key) {
    auto* self=reinterpret_cast<Object*>(object);
    if (self->editable) return PyObject_GetItem(self->editable,key);
    int id=field_id(key);
    if (id==-2) return nullptr;
    if (id<0 || (id>=static_cast<int>(base_fields) && !self->task->physical)) {
        PyErr_SetObject(PyExc_KeyError,key); return nullptr;
    }
    if (id==3 || id==6 || id==7 || id==8) {
        if (!materialize(self)) return nullptr;
        return PyObject_GetItem(self->editable,key);
    }
    return field(*self->task,id);
}
static int assign(PyObject* object,PyObject* key,PyObject* value) {
    auto* self=reinterpret_cast<Object*>(object);
    if (!materialize(self)) return -1;
    return value ? PyObject_SetItem(self->editable,key,value) : PyObject_DelItem(self->editable,key);
}
static Py_ssize_t length(PyObject* object) {
    auto* self=reinterpret_cast<Object*>(object);
    return self->editable ? PyDict_Size(self->editable) : self->task->physical ? all_fields : base_fields;
}
static int contains(PyObject* object,PyObject* key) {
    auto* self=reinterpret_cast<Object*>(object);
    if (self->editable) return PyDict_Contains(self->editable,key);
    int id=field_id(key); if (id==-2) return -1;
    return id>=0 && (id<static_cast<int>(base_fields) || self->task->physical);
}
static PyObject* keys(PyObject* object,PyObject*) {
    auto* self=reinterpret_cast<Object*>(object);
    if (self->editable) return PyDict_Keys(self->editable);
    size_t count=self->task->physical ? all_fields : base_fields;
    Ref result(PyList_New(count)); if (!result.value) return nullptr;
    for (size_t i=0;i<count;++i) {
        PyObject* value=PyUnicode_FromString(field_names[i]); if (!value) return nullptr;
        PyList_SET_ITEM(result.value,i,value);
    }
    return Py_NewRef(result.value);
}
static PyObject* iter(PyObject* object) {
    Ref list(keys(object,nullptr)); return list.value ? PyObject_GetIter(list.value) : nullptr;
}
static PyObject* items(PyObject* object,PyObject*) {
    auto* self=reinterpret_cast<Object*>(object);
    return materialize(self) ? PyDict_Items(self->editable) : nullptr;
}
static PyObject* values(PyObject* object,PyObject*) {
    auto* self=reinterpret_cast<Object*>(object);
    return materialize(self) ? PyDict_Values(self->editable) : nullptr;
}
static PyObject* get(PyObject* object,PyObject* args) {
    PyObject *key,*fallback=Py_None;
    if (!PyArg_ParseTuple(args,"O|O",&key,&fallback)) return nullptr;
    int present=contains(object,key); if (present<0) return nullptr;
    return present ? subscript(object,key) : Py_NewRef(fallback);
}
static PyObject* copy(PyObject* object,PyObject*) {
    // A public shallow copy must share its mutable children with the record,
    // exactly as dict.copy() does. Deep/saved snapshots use snapshot() instead.
    auto* self=reinterpret_cast<Object*>(object);
    return materialize(self) ? PyDict_Copy(self->editable) : nullptr;
}
static PyObject* deepcopy(PyObject* object,PyObject* memo) {
    auto* self=reinterpret_cast<Object*>(object);
    if (self->editable) {
        Ref module(PyImport_ImportModule("copy"));
        return module.value ? PyObject_CallMethod(module.value,"deepcopy","OO",self->editable,memo) : nullptr;
    }
    return snapshot(self);
}
static PyObject* pop(PyObject* object,PyObject* args) {
    auto* self=reinterpret_cast<Object*>(object);
    if (!materialize(self)) return nullptr;
    Ref method(PyObject_GetAttrString(self->editable,"pop"));
    return method.value ? PyObject_CallObject(method.value,args) : nullptr;
}
static PyObject* update(PyObject* object,PyObject* args,PyObject* kwargs) {
    auto* self=reinterpret_cast<Object*>(object);
    if (!materialize(self)) return nullptr;
    Ref method(PyObject_GetAttrString(self->editable,"update"));
    return method.value ? PyObject_Call(method.value,args,kwargs) : nullptr;
}
static PyObject* repr(PyObject* object) {
    Ref data(snapshot(reinterpret_cast<Object*>(object))); return data.value ? PyObject_Repr(data.value) : nullptr;
}
static PyObject* compare(PyObject* object,PyObject* other,int operation) {
    Ref left(snapshot(reinterpret_cast<Object*>(object)));
    if (!left.value) return nullptr;
    if (exact(other)) {
        Ref right(snapshot(reinterpret_cast<Object*>(other)));
        return right.value ? PyObject_RichCompare(left.value,right.value,operation) : nullptr;
    }
    return PyObject_RichCompare(left.value,other,operation);
}
static int traverse(PyObject* object,visitproc visit,void* arg) {
    auto* self=reinterpret_cast<Object*>(object);
    Py_VISIT(self->editable);
    if (self->task) {
        Py_VISIT(self->task->group); Py_VISIT(self->task->kind); Py_VISIT(self->task->job);
        Py_VISIT(self->task->escrow); Py_VISIT(self->task->route);
        int result=self->task->offer.traverse(visit,arg); if (result) return result;
        return self->task->materials.traverse(visit,arg);
    }
    return 0;
}
static int clear(PyObject* object) {
    auto* self=reinterpret_cast<Object*>(object);
    Py_CLEAR(self->editable); delete self->task; self->task=nullptr; return 0;
}
static void dealloc(PyObject* object) {
    PyTypeObject* type=Py_TYPE(object);
    PyObject_GC_UnTrack(object); clear(object); type->tp_free(object);
    // PyType_FromSpec creates a heap type; tp_alloc owns one type reference
    // per instance, which a custom deallocator must release itself.
    Py_DECREF(type);
}
static bool ensure_type() {
    if (task_type) return true;
    static PyMethodDef methods[]={
        {"get",get,METH_VARARGS,nullptr},{"keys",keys,METH_NOARGS,nullptr},
        {"items",items,METH_NOARGS,nullptr},{"values",values,METH_NOARGS,nullptr},
        {"copy",copy,METH_NOARGS,nullptr},{"__copy__",copy,METH_NOARGS,nullptr},
        {"__deepcopy__",deepcopy,METH_O,nullptr},
        {"pop",pop,METH_VARARGS,nullptr},{"update",reinterpret_cast<PyCFunction>(update),METH_VARARGS|METH_KEYWORDS,nullptr},
        {nullptr,nullptr,0,nullptr}};
    static PyType_Slot slots[]={
        {Py_tp_dealloc,reinterpret_cast<void*>(dealloc)}, {Py_tp_traverse,reinterpret_cast<void*>(traverse)},
        {Py_tp_clear,reinterpret_cast<void*>(clear)}, {Py_tp_methods,methods},
        {Py_tp_repr,reinterpret_cast<void*>(repr)}, {Py_tp_richcompare,reinterpret_cast<void*>(compare)},
        {Py_tp_iter,reinterpret_cast<void*>(iter)}, {Py_mp_length,reinterpret_cast<void*>(length)},
        {Py_mp_subscript,reinterpret_cast<void*>(subscript)}, {Py_mp_ass_subscript,reinterpret_cast<void*>(assign)},
        {Py_sq_contains,reinterpret_cast<void*>(contains)}, {0,nullptr}};
    static PyType_Spec specification={"cultivation.MissionTask",sizeof(Object),0,
        Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC,slots};
    task_type=reinterpret_cast<PyTypeObject*>(PyType_FromSpec(&specification));
    return task_type!=nullptr;
}

static PyObject* create(PyObject* offer,PyObject* group,PyObject* materials,PyObject* reward,PyObject* cargo,
    I day,I finish,I deadline,bool physical,I start_at,I work_start,I work_end,I return_at) {
    if (!ensure_type()) return nullptr;
    auto task=std::make_unique<Task>();
    PyObject *people=PyDict_GetItemString(group,"members"),*id=PyDict_GetItemString(group,"id"),
        *kind=PyDict_GetItemString(group,"kind"),*title=PyDict_GetItemString(offer,"title"),
        *route=PyDict_GetItemString(offer,"route");
    if (!people || !PyList_Check(people) || PyList_GET_SIZE(people)>5 || !id || !kind || !title ||
        !PyUnicode_CheckExact(id) || !PyUnicode_CheckExact(kind) || !PyUnicode_CheckExact(title) ||
        !integer(cargo,task->cargo)) return PyErr_Occurred() ? nullptr : unsupported();
    task->count=PyList_GET_SIZE(people);
    for (size_t i=0;i<task->count;++i) {
        PyObject* person=PyList_GET_ITEM(people,i);
        if (!PyDict_Check(person)) return unsupported();
        PyObject *serial=PyDict_GetItemString(person,"serial"),*role=PyDict_GetItemString(person,"role");
        if (!serial || !integer(serial,task->members[i])) return PyErr_Occurred() ? nullptr : unsupported();
        for (size_t previous=0;previous<i;++previous)
            if (task->members[previous]==task->members[i]) return unsupported();
        int assigned=1;
        if (role) {
            assigned=-1;
            for (int r=0;r<5;++r) if (PyUnicode_CheckExact(role) && PyUnicode_CompareWithASCIIString(role,role_names[r])==0) assigned=r;
            if (assigned<0) return unsupported();
        }
        task->roles[i]=static_cast<unsigned char>(assigned);
    }
    std::unordered_set<PyObject*> seen;
    if (!task->offer.capture_snapshot(offer,seen)) return PyErr_Occurred() ? nullptr : unsupported();
    seen.clear();
    if (!task->materials.capture(materials,seen)) return PyErr_Occurred() ? nullptr : unsupported();
    task->group=Py_NewRef(id); task->kind=Py_NewRef(kind); task->job=Py_NewRef(title);
    task->route=Py_NewRef(route ? route : Py_None); task->escrow=Py_NewRef(reward);
    task->start_day=day; task->finish_day=finish; task->deadline=deadline; task->physical=physical;
    task->start_at=start_at; task->work_start=work_start; task->work_end=work_end; task->return_at=return_at;
    auto* result=reinterpret_cast<Object*>(task_type->tp_alloc(task_type,0));
    if (!result) return nullptr;
    result->task=task.release(); result->editable=nullptr;
    return reinterpret_cast<PyObject*>(result);
}

static bool add_members(PyObject* target,PyObject* record) {
    Task* task=packed(record);
    if (task) {
        for (size_t i=0;i<task->count;++i) {
            Ref serial(PyLong_FromLongLong(task->members[i]));
            if (!serial.value || PySet_Add(target,serial.value)<0) return false;
        }
        return true;
    }
    Ref name(PyUnicode_FromString("members"));
    Ref members(name.value ? PyObject_GetItem(record,name.value) : nullptr);
    Ref sequence(members.value ? PySequence_Fast(members.value,"Mission members must be a sequence.") : nullptr);
    if (!sequence.value) return false;
    for (Py_ssize_t i=0;i<PySequence_Fast_GET_SIZE(sequence.value);++i)
        if (PySet_Add(target,PySequence_Fast_GET_ITEM(sequence.value,i))<0) return false;
    return true;
}
static PyObject* ids(PyObject* args) {
    PyObject *tasks,*day_object=Py_None;
    if (!PyArg_ParseTuple(args,"O|O",&tasks,&day_object)) return nullptr;
    if (!PyDict_Check(tasks)) return unsupported();
    I day=0;
    if (day_object!=Py_None && !integer(day_object,day)) return PyErr_Occurred() ? nullptr : unsupported();
    Ref result(PySet_New(nullptr)); if (!result.value) return nullptr;
    Py_ssize_t position=0; PyObject *ident,*record;
    while (PyDict_Next(tasks,&position,&ident,&record)) {
        if (day_object!=Py_None) {
            Task* task=packed(record); I start,finish;
            if (task) { start=task->start_day; finish=task->finish_day; }
            else {
                Ref a(PyMapping_GetItemString(record,"start_day")),b(PyMapping_GetItemString(record,"finish_day"));
                if (!a.value || !b.value) return nullptr;
                if (!integer(a.value,start) || !integer(b.value,finish)) return PyErr_Occurred() ? nullptr : unsupported();
            }
            if (!(start<day && day<=finish)) continue;
        }
        if (!add_members(result.value,record)) return nullptr;
    }
    return Py_NewRef(result.value);
}
static PyObject* offer_ids(PyObject* tasks) {
    if (!PyDict_Check(tasks)) return unsupported();
    Ref result(PySet_New(nullptr)); if (!result.value) return nullptr;
    Py_ssize_t position=0; PyObject *ident,*record;
    while (PyDict_Next(tasks,&position,&ident,&record)) {
        Task* task=packed(record);
        if (task) {
            const Tree* id=task->offer.field("id");
            if (!id || id->kind!=Tree::scalar) return unsupported();
            if (PySet_Add(result.value,id->value)<0) return nullptr;
        } else {
            Ref offer(PyMapping_GetItemString(record,"offer"));
            if (!offer.value) {
                if (PyErr_ExceptionMatches(PyExc_KeyError)) { PyErr_Clear(); continue; }
                return nullptr;
            }
            Ref id(PyMapping_GetItemString(offer.value,"id"));
            if (!id.value || PySet_Add(result.value,id.value)<0) return nullptr;
        }
    }
    return Py_NewRef(result.value);
}
static PyObject* info(PyObject* object) {
    if (!exact(object)) Py_RETURN_NONE;
    auto* task=reinterpret_cast<Object*>(object);
    return Py_BuildValue("{s:O,s:n}","packed",task->editable ? Py_False : Py_True,
                        "members",static_cast<Py_ssize_t>(task->task->count));
}
}

static PyObject* py_task_ids(PyObject*,PyObject* args) {
    try { return mission_state::ids(args); } catch (const std::bad_alloc&) { return PyErr_NoMemory(); }
}
static PyObject* py_task_offer_ids(PyObject*,PyObject* tasks) {
    try { return mission_state::offer_ids(tasks); } catch (const std::bad_alloc&) { return PyErr_NoMemory(); }
}
static PyObject* py_task_info(PyObject*,PyObject* task) { return mission_state::info(task); }
