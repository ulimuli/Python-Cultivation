#pragma once
#include "object_slots.h"
namespace cohort_fields {
struct Slots:object_fields::Slots<7> {
    enum Field {FIRST,COUNT,BORN,STATUS,JOB,RANK,MORTALITY};
    Slots():object_fields::Slots<7>("Cohort",{"first","count","born","status","job","rank","mortality"}){}
};
}
