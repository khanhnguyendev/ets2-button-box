/**
 * Shared memory layout written by ets2_buttonbox.dll and read by
 * server/telemetry.py. Keep both in sync; bump EBB_LAYOUT_VERSION on any
 * change.
 *
 * Consistency: `seq` is a seqlock. The writer makes it odd before copying the
 * body and even afterwards. A reader copies the block and accepts it only if
 * `seq` was even and unchanged across the copy.
 *
 * Every value has a "valid" bit: a field is meaningful only while its bit is
 * set (channel/config attribute currently provided by the game).
 */
#pragma once
#include <stddef.h>
#include <stdint.h>

#define EBB_SHM_NAME        "Local\\ETS2ButtonBox"
#define EBB_MAGIC           0x58424245u   /* "EBBX" little endian */
#define EBB_LAYOUT_VERSION  3u
#define EBB_TEXT_LEN        64            /* UTF-8, NUL terminated, may be truncated */
#define EBB_EVENT_TEXT_LEN  48
#define EBB_EVENT_SLOTS     16            /* ring buffer of gameplay events */

/* Bits in ebb_shared_t::valid (numeric fields and strings). */
enum ebb_valid_bit {
    EBB_V_SPEED = 0,         /* truck.speed */
    EBB_V_RPM,               /* truck.engine.rpm */
    EBB_V_GEAR,              /* truck.displayed.gear */
    EBB_V_SHIFTER,           /* controls config: shifter.type */
    EBB_V_CRUISE,            /* truck.cruise_control */
    EBB_V_RETARDER,          /* truck.brake.retarder */
    EBB_V_SPEED_LIMIT,       /* truck.navigation.speed.limit */
    EBB_V_FUEL,              /* truck.fuel.amount */
    EBB_V_ADBLUE,            /* truck.adblue */
    EBB_V_OIL_TEMP,          /* truck.oil.temperature */
    EBB_V_WATER_TEMP,        /* truck.water.temperature */
    EBB_V_WEAR_ENGINE,       /* truck.wear.engine */
    EBB_V_WEAR_TRANSMISSION, /* truck.wear.transmission */
    EBB_V_WEAR_CABIN,        /* truck.wear.cabin */
    EBB_V_WEAR_CHASSIS,      /* truck.wear.chassis */
    EBB_V_WEAR_WHEELS,       /* truck.wear.wheels */
    EBB_V_NAV_DISTANCE,      /* truck.navigation.distance */
    EBB_V_NAV_TIME,          /* truck.navigation.time */
    EBB_V_GAME_TIME,         /* game.time */
    EBB_V_REST_STOP,         /* rest.stop */
    EBB_V_CARGO_DAMAGE,      /* job.cargo.damage */
    EBB_V_FUEL_CAPACITY,     /* truck config: fuel.capacity */
    EBB_V_ADBLUE_CAPACITY,   /* truck config: adblue.capacity */
    EBB_V_RPM_LIMIT,         /* truck config: rpm.limit */
    EBB_V_RETARDER_STEPS,    /* truck config: retarder.steps */
    EBB_V_JOB,               /* job config received (job_active is meaningful) */
    EBB_V_CARGO_MASS,        /* job config: cargo.mass */
    EBB_V_DELIVERY_TIME,     /* job config: delivery.time */
    EBB_V_CARGO,             /* job config: cargo */
    EBB_V_SOURCE_CITY,       /* job config: source.city */
    EBB_V_DESTINATION_CITY,  /* job config: destination.city */
    EBB_V_BRAKE_TEMP,        /* truck.brake.temperature */
    EBB_V_AIR_PRESSURE,      /* truck.brake.air.pressure */
    EBB_V_AIR_WARN_LEVEL,    /* truck config: brake.air.pressure.warning */
    EBB_V_FUEL_RANGE,        /* truck.fuel.range */
    EBB_V_STEERING,          /* truck.effective.steering */
    EBB_V_ODOMETER,          /* truck.odometer */
    EBB_V_ACCEL,             /* truck.local.acceleration.linear */
    EBB_V_TRUCK_HEADING,     /* truck.world.placement */
    EBB_V_TRAILER_HEADING,   /* trailer.0.world.placement */
    EBB_V_PLANNED_KM,        /* job config: planned_distance.km */
    EBB_V_INCOME,            /* job config: income */
};

/* ebb_event_t::kind */
enum ebb_event_kind {
    EBB_EV_NONE = 0,
    EBB_EV_FINED,            /* player.fined: amount, text_a = offence id */
    EBB_EV_TOLL,             /* player.tollgate.paid: amount */
    EBB_EV_FERRY,            /* player.use.ferry: amount, text_a = source, text_b = target */
    EBB_EV_TRAIN,            /* player.use.train: same as ferry */
    EBB_EV_DELIVERED,        /* job.delivered: amount = revenue, xp, value_a = distance km,
                                value_b = cargo damage, text_a/b = job source/destination city */
    EBB_EV_CANCELLED,        /* job.cancelled: amount = penalty, text_a/b = job cities */
};

/* Bits in ebb_shared_t::bools (value) and ::bools_valid (provided). */
enum ebb_bool_bit {
    EBB_B_LBLINKER = 0,      /* truck.lblinker (logical, steady) */
    EBB_B_RBLINKER,          /* truck.rblinker */
    EBB_B_LIGHT_LBLINKER,    /* truck.light.lblinker (lamp currently lit) */
    EBB_B_LIGHT_RBLINKER,    /* truck.light.rblinker */
    EBB_B_HAZARD,            /* truck.hazard.warning */
    EBB_B_BEACON,            /* truck.light.beacon */
    EBB_B_PARKING_LIGHTS,    /* truck.light.parking */
    EBB_B_LOW_BEAM,          /* truck.light.beam.low */
    EBB_B_HIGH_BEAM,         /* truck.light.beam.high */
    EBB_B_WIPERS,            /* truck.wipers */
    EBB_B_PARKING_BRAKE,     /* truck.brake.parking */
    EBB_B_ENGINE_ENABLED,    /* truck.engine.enabled */
    EBB_B_AIR_WARNING,       /* truck.brake.air.pressure.warning */
    EBB_B_OIL_PRESSURE_WARNING,   /* truck.oil.pressure.warning */
    EBB_B_WATER_TEMP_WARNING,     /* truck.water.temperature.warning */
    EBB_B_BATTERY_WARNING,        /* truck.battery.voltage.warning */
    EBB_B_TRAILER_CONNECTED,      /* trailer.0.connected (first trailer) */
    EBB_B_MOTOR_BRAKE,            /* truck.brake.motor */
    EBB_B_DIFF_LOCK,              /* truck.differential_lock */
    EBB_B_LIFT_AXLE,              /* truck.lift_axle */
    EBB_B_TRAILER_LIFT_AXLE,      /* truck.trailer.lift_axle */
    EBB_B_FUEL_WARNING,           /* truck.fuel.warning */
    EBB_B_AIR_EMERGENCY,          /* truck.brake.air.pressure.emergency */
};

enum ebb_shifter {
    EBB_SHIFTER_UNKNOWN   = 0,
    EBB_SHIFTER_ARCADE    = 1,
    EBB_SHIFTER_AUTOMATIC = 2,
    EBB_SHIFTER_MANUAL    = 3,
    EBB_SHIFTER_HSHIFTER  = 4,
};

#pragma pack(push, 1)
struct ebb_event_t {
    uint32_t serial;            /*   0 1-based, 0 = empty slot */
    uint8_t  kind;              /*   4 ebb_event_kind */
    uint8_t  reserved[3];       /*   5 */
    uint32_t game_time;         /*   8 game minutes when it happened (0 if unknown) */
    int32_t  xp;                /*  12 */
    int64_t  amount;            /*  16 native game currency */
    float    value_a;           /*  24 */
    float    value_b;           /*  28 */
    char     text_a[EBB_EVENT_TEXT_LEN]; /* 32 */
    char     text_b[EBB_EVENT_TEXT_LEN]; /* 80 */
};                              /* 128 bytes */

struct ebb_shared_t {
    /* header (written once at init) */
    uint32_t magic;             /*   0 EBB_MAGIC */
    uint32_t layout_version;    /*   4 EBB_LAYOUT_VERSION */
    uint32_t size;              /*   8 sizeof(ebb_shared_t) */
    uint32_t seq;               /*  12 seqlock counter, odd while writing */

    /* body (copied under the seqlock at every frame end) */
    uint64_t heartbeat_ms;      /*  16 GetTickCount64() at last frame end, 0 = plugin stopped */
    uint32_t game_version;      /*  24 SCS telemetry game version (major << 16 | minor) */
    uint8_t  paused;            /*  28 1 while the game is paused / in menu */
    uint8_t  game_id;           /*  29 1 = ETS2, 2 = ATS, 0 = other */
    uint8_t  shifter;           /*  30 ebb_shifter */
    uint8_t  job_active;        /*  31 1 = a job is in progress (valid if EBB_V_JOB) */
    uint64_t valid;             /*  32 ebb_valid_bit mask */
    uint32_t bools;             /*  40 ebb_bool_bit values */
    uint32_t bools_valid;       /*  44 ebb_bool_bit provided mask */

    float    speed;             /*  48 m/s, negative when reversing */
    float    rpm;               /*  52 */
    int32_t  gear;              /*  56 >0 forward, 0 neutral, <0 reverse */
    float    cruise;            /*  60 m/s, 0 = off */
    uint32_t retarder;          /*  64 current level */
    float    speed_limit;       /*  68 m/s, 0 = unknown */
    float    fuel;              /*  72 litres */
    float    adblue;            /*  76 litres */
    float    oil_temp;          /*  80 deg C */
    float    water_temp;        /*  84 deg C */
    float    wear_engine;       /*  88 0..1 */
    float    wear_transmission; /*  92 */
    float    wear_cabin;        /*  96 */
    float    wear_chassis;      /* 100 */
    float    wear_wheels;       /* 104 */
    float    nav_distance;      /* 108 metres */
    float    nav_time;          /* 112 seconds */
    uint32_t game_time;         /* 116 game minutes since day 0 00:00 */
    int32_t  rest_stop;         /* 120 game minutes until rest */
    float    cargo_damage;      /* 124 0..1 */
    float    fuel_capacity;     /* 128 litres */
    float    adblue_capacity;   /* 132 litres */
    float    rpm_limit;         /* 136 */
    uint32_t retarder_steps;    /* 140 0 = no retarder */
    float    cargo_mass;        /* 144 kg */
    uint32_t delivery_time;     /* 148 absolute game minutes */
    char     cargo[EBB_TEXT_LEN];            /* 152 */
    char     source_city[EBB_TEXT_LEN];      /* 216 */
    char     destination_city[EBB_TEXT_LEN]; /* 280 */

    /* v3 */
    float    brake_temp;        /* 344 deg C */
    float    air_pressure;      /* 348 psi */
    float    air_warn_level;    /* 352 psi */
    float    fuel_range;        /* 356 km */
    float    steering;          /* 360 -1..1, positive = counterclockwise (left) */
    float    odometer;          /* 364 km */
    float    accel_x;           /* 368 m/s^2, vehicle space (x right, y up, z backward) */
    float    accel_y;           /* 372 */
    float    accel_z;           /* 376 */
    float    truck_heading;     /* 380 0..1, counterclockwise from north */
    float    trailer_heading;   /* 384 */
    uint32_t planned_km;        /* 388 */
    uint64_t income;            /* 392 */
    uint32_t plugin_session;    /* 400 random id chosen at plugin init */
    uint32_t event_serial;      /* 404 serial of the newest event, 0 = none yet */
    ebb_event_t events[EBB_EVENT_SLOTS]; /* 408, slot = (serial - 1) % EBB_EVENT_SLOTS */
};                              /* 2456 bytes */
#pragma pack(pop)

#ifdef __cplusplus
static_assert(sizeof(ebb_event_t) == 128, "event layout");
static_assert(sizeof(ebb_shared_t) == 2456, "update server/telemetry.py when the layout changes");
static_assert(offsetof(ebb_shared_t, speed) == 48, "layout");
static_assert(offsetof(ebb_shared_t, delivery_time) == 148, "layout");
static_assert(offsetof(ebb_shared_t, destination_city) == 280, "layout");
static_assert(offsetof(ebb_shared_t, income) == 392, "layout");
static_assert(offsetof(ebb_shared_t, events) == 408, "layout");
#endif

#define EBB_BODY_OFFSET 16u
