#pragma once
#include "object_slots.h"
namespace clock_fields {
struct Slots:object_fields::Slots<8> {
    enum Field {NAME,TEMPLATE,COUNT,NEXT,MISSED,DEAD,PRIMARY,PLAIN};
    Slots():object_fields::Slots<8>("_Schedule",{"name","template","count","next_feed","missed_since","dead","primary","plain"}){}
};
}
