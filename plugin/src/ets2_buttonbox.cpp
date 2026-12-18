/**
 * ETS2 Button Box telemetry plugin.
 *
 * Registers for a fixed set of SCS telemetry channels, keeps the latest
 * values in a private struct, and publishes it to a named shared memory
 * block at every frame end. Based on examples/telemetry_mem.
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#include "scssdk_telemetry.h"
#include "eurotrucks2/scssdk_eut2.h"
#include "eurotrucks2/scssdk_telemetry_eut2.h"
#include "amtrucks/scssdk_ats.h"
#include "amtrucks/scssdk_telemetry_ats.h"

#include "shared_layout.h"

static scs_log_t g_game_log = NULL;
static HANDLE g_mapping = NULL;
static ebb_shared_t *g_shm = NULL;
static ebb_shared_t g_state;  /* private copy, filled by callbacks */

static void log_line(const scs_log_type_t type, const char *const fmt, ...)
{
    if (!g_game_log) {
        return;
    }
    char text[512];
    va_list args;
    va_start(args, fmt);
    vsnprintf_s(text, sizeof(text), _TRUNCATE, fmt, args);
    va_end(args);
    char line[540];
    _snprintf_s(line, sizeof(line), _TRUNCATE, "[buttonbox] %s", text);
    g_game_log(type, line);
}

/* ------------------------------------------------------------------ shm */

static void publish(void)
{
    if (!g_shm) {
        return;
    }
    volatile LONG *seq = reinterpret_cast<volatile LONG *>(&g_shm->seq);
    InterlockedIncrement(seq);  /* odd: write in progress (full barrier) */
    memcpy(reinterpret_cast<char *>(g_shm) + EBB_BODY_OFFSET,
           reinterpret_cast<const char *>(&g_state) + EBB_BODY_OFFSET,
           sizeof(ebb_shared_t) - EBB_BODY_OFFSET);
    InterlockedIncrement(seq);  /* even: consistent */
}

static void close_shm(void)
{
    if (g_shm) {
        g_state.heartbeat_ms = 0;  /* tell readers we are gone */
        g_state.valid = 0;
        g_state.bools_valid = 0;
        publish();
        UnmapViewOfFile(g_shm);
        g_shm = NULL;
    }
    if (g_mapping) {
        CloseHandle(g_mapping);
        g_mapping = NULL;
    }
}

static bool open_shm(void)
{
    g_mapping = CreateFileMappingA(INVALID_HANDLE_VALUE, NULL, PAGE_READWRITE | SEC_COMMIT,
                                   0, sizeof(ebb_shared_t), EBB_SHM_NAME);
    if (!g_mapping) {
        log_line(SCS_LOG_TYPE_error, "CreateFileMapping failed (%lu)", GetLastError());
        return false;
    }
    /* ERROR_ALREADY_EXISTS is fine: the server may still hold the block open
       from a previous game session. Sections are page sized, so a block left
       over from an older (smaller) layout is still large enough. */
    g_shm = static_cast<ebb_shared_t *>(MapViewOfFile(g_mapping, FILE_MAP_ALL_ACCESS, 0, 0, 0));
    if (!g_shm) {
        log_line(SCS_LOG_TYPE_error, "MapViewOfFile failed (%lu)", GetLastError());
        close_shm();
        return false;
    }
    g_shm->magic = 0;  /* invalid until the header is complete */
    g_shm->layout_version = EBB_LAYOUT_VERSION;
    g_shm->size = sizeof(ebb_shared_t);
    if (g_shm->seq & 1u) {
        g_shm->seq++;  /* a previous writer died mid-update */
    }
    publish();
    MemoryBarrier();
    g_shm->magic = EBB_MAGIC;
    return true;
}

/* ------------------------------------------------------------------ helpers */

static inline void set_valid(int bit, bool ok)
{
    if (ok) {
        g_state.valid |= (1ull << bit);
    } else {
        g_state.valid &= ~(1ull << bit);
    }
}

static void copy_text(char (&dst)[EBB_TEXT_LEN], const char *src, int bit)
{
    if (src) {
        strncpy_s(dst, sizeof(dst), src, _TRUNCATE);
        set_valid(bit, true);
    } else {
        dst[0] = 0;
        set_valid(bit, false);
    }
}

/* ------------------------------------------------------------------ channel callbacks */

/* Context for a numeric channel: where to store the value and its valid bit. */
struct binding_t {
    void *field;
    int bit;
};

static SCSAPI_VOID store_float(const scs_string_t, const scs_u32_t, const scs_value_t *const value, const scs_context_t context)
{
    const binding_t *b = static_cast<const binding_t *>(context);
    const bool ok = value && value->type == SCS_VALUE_TYPE_float;
    if (ok) {
        *static_cast<float *>(b->field) = value->value_float.value;
    }
    set_valid(b->bit, ok);
}

static SCSAPI_VOID store_s32(const scs_string_t, const scs_u32_t, const scs_value_t *const value, const scs_context_t context)
{
    const binding_t *b = static_cast<const binding_t *>(context);
    const bool ok = value && value->type == SCS_VALUE_TYPE_s32;
    if (ok) {
        *static_cast<int32_t *>(b->field) = value->value_s32.value;
    }
    set_valid(b->bit, ok);
}

static SCSAPI_VOID store_u32(const scs_string_t, const scs_u32_t, const scs_value_t *const value, const scs_context_t context)
{
    const binding_t *b = static_cast<const binding_t *>(context);
    const bool ok = value && value->type == SCS_VALUE_TYPE_u32;
    if (ok) {
        *static_cast<uint32_t *>(b->field) = value->value_u32.value;
    }
    set_valid(b->bit, ok);
}

/* fvector channel: context is a binding to the x component; y and z follow it. */
static SCSAPI_VOID store_fvector(const scs_string_t, const scs_u32_t, const scs_value_t *const value, const scs_context_t context)
{
    const binding_t *b = static_cast<const binding_t *>(context);
    const bool ok = value && value->type == SCS_VALUE_TYPE_fvector;
    if (ok) {
        float *f = static_cast<float *>(b->field);
        f[0] = value->value_fvector.x;
        f[1] = value->value_fvector.y;
        f[2] = value->value_fvector.z;
    }
    set_valid(b->bit, ok);
}

/* dplacement channel: only the heading is kept. */
static SCSAPI_VOID store_heading(const scs_string_t, const scs_u32_t, const scs_value_t *const value, const scs_context_t context)
{
    const binding_t *b = static_cast<const binding_t *>(context);
    const bool ok = value && value->type == SCS_VALUE_TYPE_dplacement;
    if (ok) {
        *static_cast<float *>(b->field) = value->value_dplacement.orientation.heading;
    }
    set_valid(b->bit, ok);
}

/* Bool channels: context is the ebb_bool_bit number. */
static SCSAPI_VOID store_bool(const scs_string_t, const scs_u32_t, const scs_value_t *const value, const scs_context_t context)
{
    const uint32_t mask = 1u << static_cast<int>(reinterpret_cast<intptr_t>(context));
    if (value && value->type == SCS_VALUE_TYPE_bool) {
        g_state.bools_valid |= mask;
        if (value->value_bool.value) {
            g_state.bools |= mask;
        } else {
            g_state.bools &= ~mask;
        }
    } else {
        g_state.bools_valid &= ~mask;
        g_state.bools &= ~mask;
    }
}

#define BIND(field, bit) static binding_t b_##field = { &g_state.field, bit }
BIND(speed, EBB_V_SPEED);
BIND(rpm, EBB_V_RPM);
BIND(gear, EBB_V_GEAR);
BIND(cruise, EBB_V_CRUISE);
BIND(retarder, EBB_V_RETARDER);
BIND(speed_limit, EBB_V_SPEED_LIMIT);
BIND(fuel, EBB_V_FUEL);
BIND(adblue, EBB_V_ADBLUE);
BIND(oil_temp, EBB_V_OIL_TEMP);
BIND(water_temp, EBB_V_WATER_TEMP);
BIND(wear_engine, EBB_V_WEAR_ENGINE);
BIND(wear_transmission, EBB_V_WEAR_TRANSMISSION);
BIND(wear_cabin, EBB_V_WEAR_CABIN);
BIND(wear_chassis, EBB_V_WEAR_CHASSIS);
BIND(wear_wheels, EBB_V_WEAR_WHEELS);
BIND(nav_distance, EBB_V_NAV_DISTANCE);
BIND(nav_time, EBB_V_NAV_TIME);
BIND(game_time, EBB_V_GAME_TIME);
BIND(rest_stop, EBB_V_REST_STOP);
BIND(cargo_damage, EBB_V_CARGO_DAMAGE);
BIND(brake_temp, EBB_V_BRAKE_TEMP);
BIND(air_pressure, EBB_V_AIR_PRESSURE);
BIND(fuel_range, EBB_V_FUEL_RANGE);
BIND(steering, EBB_V_STEERING);
BIND(odometer, EBB_V_ODOMETER);
BIND(accel_x, EBB_V_ACCEL);
BIND(truck_heading, EBB_V_TRUCK_HEADING);
BIND(trailer_heading, EBB_V_TRAILER_HEADING);
#undef BIND

/* ------------------------------------------------------------------ configuration */

static const scs_named_value_t *find_attribute(const scs_telemetry_configuration_t &cfg, const char *name,
                                               scs_value_type_t type)
{
    for (const scs_named_value_t *a = cfg.attributes; a->name; ++a) {
        if (a->index == SCS_U32_NIL && strcmp(a->name, name) == 0) {
            return a->value.type == type ? a : NULL;
        }
    }
    return NULL;
}

static void config_float(const scs_telemetry_configuration_t &cfg, const char *name, float &dst, int bit)
{
    const scs_named_value_t *a = find_attribute(cfg, name, SCS_VALUE_TYPE_float);
    if (a) {
        dst = a->value.value_float.value;
    }
    set_valid(bit, a != NULL);
}

static void config_u32(const scs_telemetry_configuration_t &cfg, const char *name, uint32_t &dst, int bit)
{
    const scs_named_value_t *a = find_attribute(cfg, name, SCS_VALUE_TYPE_u32);
    if (a) {
        dst = a->value.value_u32.value;
    }
    set_valid(bit, a != NULL);
}

static void config_u64(const scs_telemetry_configuration_t &cfg, const char *name, uint64_t &dst, int bit)
{
    const scs_named_value_t *a = find_attribute(cfg, name, SCS_VALUE_TYPE_u64);
    if (a) {
        dst = a->value.value_u64.value;
    }
    set_valid(bit, a != NULL);
}

static void config_text(const scs_telemetry_configuration_t &cfg, const char *name, char (&dst)[EBB_TEXT_LEN], int bit)
{
    const scs_named_value_t *a = find_attribute(cfg, name, SCS_VALUE_TYPE_string);
    copy_text(dst, a ? a->value.value_string.value : NULL, bit);
}

static SCSAPI_VOID on_configuration(const scs_event_t, const void *const event_info, const scs_context_t)
{
    const scs_telemetry_configuration_t &cfg = *static_cast<const scs_telemetry_configuration_t *>(event_info);

    if (strcmp(cfg.id, SCS_TELEMETRY_CONFIG_controls) == 0) {
        const scs_named_value_t *a = find_attribute(cfg, SCS_TELEMETRY_CONFIG_ATTRIBUTE_shifter_type, SCS_VALUE_TYPE_string);
        uint8_t s = EBB_SHIFTER_UNKNOWN;
        if (a) {
            const char *v = a->value.value_string.value;
            if (strcmp(v, SCS_SHIFTER_TYPE_arcade) == 0)         s = EBB_SHIFTER_ARCADE;
            else if (strcmp(v, SCS_SHIFTER_TYPE_automatic) == 0) s = EBB_SHIFTER_AUTOMATIC;
            else if (strcmp(v, SCS_SHIFTER_TYPE_manual) == 0)    s = EBB_SHIFTER_MANUAL;
            else if (strcmp(v, SCS_SHIFTER_TYPE_hshifter) == 0)  s = EBB_SHIFTER_HSHIFTER;
        }
        g_state.shifter = s;
        set_valid(EBB_V_SHIFTER, s != EBB_SHIFTER_UNKNOWN);
    }
    else if (strcmp(cfg.id, SCS_TELEMETRY_CONFIG_truck) == 0) {
        /* An empty attribute set (truck removed) clears everything below. */
        config_float(cfg, SCS_TELEMETRY_CONFIG_ATTRIBUTE_fuel_capacity, g_state.fuel_capacity, EBB_V_FUEL_CAPACITY);
        config_float(cfg, SCS_TELEMETRY_CONFIG_ATTRIBUTE_adblue_capacity, g_state.adblue_capacity, EBB_V_ADBLUE_CAPACITY);
        config_float(cfg, SCS_TELEMETRY_CONFIG_ATTRIBUTE_rpm_limit, g_state.rpm_limit, EBB_V_RPM_LIMIT);
        config_u32(cfg, SCS_TELEMETRY_CONFIG_ATTRIBUTE_retarder_step_count, g_state.retarder_steps, EBB_V_RETARDER_STEPS);
        config_float(cfg, SCS_TELEMETRY_CONFIG_ATTRIBUTE_air_pressure_warning, g_state.air_warn_level, EBB_V_AIR_WARN_LEVEL);
    }
    else if (strcmp(cfg.id, SCS_TELEMETRY_CONFIG_job) == 0) {
        /* "If empty set of attributes is returned, there is no job." */
        g_state.job_active = cfg.attributes->name ? 1 : 0;
        set_valid(EBB_V_JOB, true);
        config_text(cfg, SCS_TELEMETRY_CONFIG_ATTRIBUTE_cargo, g_state.cargo, EBB_V_CARGO);
        config_text(cfg, SCS_TELEMETRY_CONFIG_ATTRIBUTE_source_city, g_state.source_city, EBB_V_SOURCE_CITY);
        config_text(cfg, SCS_TELEMETRY_CONFIG_ATTRIBUTE_destination_city, g_state.destination_city, EBB_V_DESTINATION_CITY);
        config_float(cfg, SCS_TELEMETRY_CONFIG_ATTRIBUTE_cargo_mass, g_state.cargo_mass, EBB_V_CARGO_MASS);
        config_u32(cfg, SCS_TELEMETRY_CONFIG_ATTRIBUTE_delivery_time, g_state.delivery_time, EBB_V_DELIVERY_TIME);
        config_u32(cfg, SCS_TELEMETRY_CONFIG_ATTRIBUTE_planned_distance_km, g_state.planned_km, EBB_V_PLANNED_KM);
        config_u64(cfg, SCS_TELEMETRY_CONFIG_ATTRIBUTE_income, g_state.income, EBB_V_INCOME);
    }
}

/* ------------------------------------------------------------------ gameplay events */

static const scs_named_value_t *event_attr(const scs_named_value_t *attrs, const char *name, scs_value_type_t type)
{
    for (const scs_named_value_t *a = attrs; a && a->name; ++a) {
        if (strcmp(a->name, name) == 0) {
            return a->value.type == type ? a : NULL;
        }
    }
    return NULL;
}

static void event_text(char (&dst)[EBB_EVENT_TEXT_LEN], const char *src)
{
    if (src) {
        strncpy_s(dst, sizeof(dst), src, _TRUNCATE);
    } else {
        dst[0] = 0;
    }
}

static SCSAPI_VOID on_gameplay(const scs_event_t, const void *const event_info, const scs_context_t)
{
    const scs_telemetry_gameplay_event_t &ev = *static_cast<const scs_telemetry_gameplay_event_t *>(event_info);
    const scs_named_value_t *attrs = ev.attributes;
    uint8_t kind = EBB_EV_NONE;
    const char *amount_attr = NULL;
    if (strcmp(ev.id, SCS_TELEMETRY_GAMEPLAY_EVENT_player_fined) == 0) {
        kind = EBB_EV_FINED; amount_attr = SCS_TELEMETRY_GAMEPLAY_EVENT_ATTRIBUTE_fine_amount;
    } else if (strcmp(ev.id, SCS_TELEMETRY_GAMEPLAY_EVENT_player_tollgate_paid) == 0) {
        kind = EBB_EV_TOLL; amount_attr = SCS_TELEMETRY_GAMEPLAY_EVENT_ATTRIBUTE_pay_amount;
    } else if (strcmp(ev.id, SCS_TELEMETRY_GAMEPLAY_EVENT_player_use_ferry) == 0) {
        kind = EBB_EV_FERRY; amount_attr = SCS_TELEMETRY_GAMEPLAY_EVENT_ATTRIBUTE_pay_amount;
    } else if (strcmp(ev.id, SCS_TELEMETRY_GAMEPLAY_EVENT_player_use_train) == 0) {
        kind = EBB_EV_TRAIN; amount_attr = SCS_TELEMETRY_GAMEPLAY_EVENT_ATTRIBUTE_pay_amount;
    } else if (strcmp(ev.id, SCS_TELEMETRY_GAMEPLAY_EVENT_job_delivered) == 0) {
        kind = EBB_EV_DELIVERED; amount_attr = SCS_TELEMETRY_GAMEPLAY_EVENT_ATTRIBUTE_revenue;
    } else if (strcmp(ev.id, SCS_TELEMETRY_GAMEPLAY_EVENT_job_cancelled) == 0) {
        kind = EBB_EV_CANCELLED; amount_attr = SCS_TELEMETRY_GAMEPLAY_EVENT_ATTRIBUTE_cancel_penalty;
    } else {
        return;
    }

    const uint32_t serial = g_state.event_serial + 1;
    ebb_event_t &e = g_state.events[(serial - 1) % EBB_EVENT_SLOTS];
    memset(&e, 0, sizeof(e));
    e.serial = serial;
    e.kind = kind;
    e.game_time = (g_state.valid >> EBB_V_GAME_TIME & 1) ? g_state.game_time : 0;
    const scs_named_value_t *a = event_attr(attrs, amount_attr, SCS_VALUE_TYPE_s64);
    e.amount = a ? a->value.value_s64.value : 0;

    if (kind == EBB_EV_FINED) {
        a = event_attr(attrs, SCS_TELEMETRY_GAMEPLAY_EVENT_ATTRIBUTE_fine_offence, SCS_VALUE_TYPE_string);
        event_text(e.text_a, a ? a->value.value_string.value : NULL);
    } else if (kind == EBB_EV_FERRY || kind == EBB_EV_TRAIN) {
        a = event_attr(attrs, SCS_TELEMETRY_GAMEPLAY_EVENT_ATTRIBUTE_source_name, SCS_VALUE_TYPE_string);
        event_text(e.text_a, a ? a->value.value_string.value : NULL);
        a = event_attr(attrs, SCS_TELEMETRY_GAMEPLAY_EVENT_ATTRIBUTE_target_name, SCS_VALUE_TYPE_string);
        event_text(e.text_b, a ? a->value.value_string.value : NULL);
    } else {
        /* Job events: the job configuration is still the finished job's. */
        event_text(e.text_a, (g_state.valid >> EBB_V_SOURCE_CITY & 1) ? g_state.source_city : NULL);
        event_text(e.text_b, (g_state.valid >> EBB_V_DESTINATION_CITY & 1) ? g_state.destination_city : NULL);
        if (kind == EBB_EV_DELIVERED) {
            a = event_attr(attrs, SCS_TELEMETRY_GAMEPLAY_EVENT_ATTRIBUTE_earned_xp, SCS_VALUE_TYPE_s32);
            e.xp = a ? a->value.value_s32.value : 0;
            a = event_attr(attrs, SCS_TELEMETRY_GAMEPLAY_EVENT_ATTRIBUTE_distance_km, SCS_VALUE_TYPE_float);
            e.value_a = a ? a->value.value_float.value : 0.0f;
            a = event_attr(attrs, SCS_TELEMETRY_GAMEPLAY_EVENT_ATTRIBUTE_cargo_damage, SCS_VALUE_TYPE_float);
            e.value_b = a ? a->value.value_float.value : 0.0f;
        }
    }
    g_state.event_serial = serial;
    log_line(SCS_LOG_TYPE_message, "Gameplay event %s (#%u)", ev.id, serial);
}

/* ------------------------------------------------------------------ events */

static SCSAPI_VOID on_frame_end(const scs_event_t, const void *const, const scs_context_t)
{
    g_state.heartbeat_ms = GetTickCount64();
    publish();
}

static SCSAPI_VOID on_pause(const scs_event_t event, const void *const, const scs_context_t)
{
    g_state.paused = (event == SCS_TELEMETRY_EVENT_paused) ? 1 : 0;
}

/* ------------------------------------------------------------------ API */

SCSAPI_RESULT scs_telemetry_init(const scs_u32_t version, const scs_telemetry_init_params_t *const params)
{
    if (version != SCS_TELEMETRY_VERSION_1_00) {
        return SCS_RESULT_unsupported;
    }
    const scs_telemetry_init_params_v100_t *const p = static_cast<const scs_telemetry_init_params_v100_t *>(params);
    g_game_log = p->common.log;

    memset(&g_state, 0, sizeof(g_state));
    g_state.game_version = p->common.game_version;
    if (strcmp(p->common.game_id, SCS_GAME_ID_EUT2) == 0) {
        g_state.game_id = 1;
    } else if (strcmp(p->common.game_id, SCS_GAME_ID_ATS) == 0) {
        g_state.game_id = 2;
    }
    log_line(SCS_LOG_TYPE_message, "Game '%s' telemetry %u.%u, shared memory layout v%u",
             p->common.game_id, SCS_GET_MAJOR_VERSION(p->common.game_version),
             SCS_GET_MINOR_VERSION(p->common.game_version), EBB_LAYOUT_VERSION);

    const bool events_ok =
        p->register_for_event(SCS_TELEMETRY_EVENT_frame_end, on_frame_end, NULL) == SCS_RESULT_ok &&
        p->register_for_event(SCS_TELEMETRY_EVENT_paused, on_pause, NULL) == SCS_RESULT_ok &&
        p->register_for_event(SCS_TELEMETRY_EVENT_started, on_pause, NULL) == SCS_RESULT_ok &&
        p->register_for_event(SCS_TELEMETRY_EVENT_configuration, on_configuration, NULL) == SCS_RESULT_ok;
    if (!events_ok) {
        log_line(SCS_LOG_TYPE_error, "Unable to register event callbacks");
        g_game_log = NULL;
        return SCS_RESULT_generic_error;
    }
    g_state.paused = 1;  /* the game always starts paused */
    g_state.plugin_session = static_cast<uint32_t>(GetTickCount64() ^ (GetCurrentProcessId() << 16)) | 1u;

    /* Gameplay events (fines, tolls, deliveries) need telemetry 1.14+; optional. */
    if (p->register_for_event(SCS_TELEMETRY_EVENT_gameplay, on_gameplay, NULL) != SCS_RESULT_ok) {
        log_line(SCS_LOG_TYPE_warning, "Gameplay events not available");
    }

    if (!open_shm()) {
        g_game_log = NULL;
        return SCS_RESULT_generic_error;
    }

    struct channel_t {
        const char *name;
        scs_value_type_t type;
        scs_telemetry_channel_callback_t cb;
        scs_context_t ctx;
    };
#define NUM(name, type, cb, field) { name, SCS_VALUE_TYPE_##type, cb, &b_##field }
#define FLAG(name, bit)            { name, SCS_VALUE_TYPE_bool, store_bool, reinterpret_cast<scs_context_t>(static_cast<intptr_t>(bit)) }
    const channel_t channels[] = {
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_speed,                   float, store_float, speed),
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_engine_rpm,              float, store_float, rpm),
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_displayed_gear,          s32,   store_s32,   gear),
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_cruise_control,          float, store_float, cruise),
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_retarder_level,          u32,   store_u32,   retarder),
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_navigation_speed_limit,  float, store_float, speed_limit),
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_fuel,                    float, store_float, fuel),
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_adblue,                  float, store_float, adblue),
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_oil_temperature,         float, store_float, oil_temp),
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_water_temperature,       float, store_float, water_temp),
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_wear_engine,             float, store_float, wear_engine),
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_wear_transmission,       float, store_float, wear_transmission),
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_wear_cabin,              float, store_float, wear_cabin),
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_wear_chassis,            float, store_float, wear_chassis),
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_wear_wheels,             float, store_float, wear_wheels),
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_navigation_distance,     float, store_float, nav_distance),
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_navigation_time,         float, store_float, nav_time),
        NUM(SCS_TELEMETRY_CHANNEL_game_time,                     u32,   store_u32,   game_time),
        NUM(SCS_TELEMETRY_CHANNEL_next_rest_stop,                s32,   store_s32,   rest_stop),
        NUM(SCS_TELEMETRY_JOB_CHANNEL_cargo_damage,              float, store_float, cargo_damage),
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_brake_temperature,       float, store_float, brake_temp),
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_brake_air_pressure,      float, store_float, air_pressure),
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_fuel_range,              float, store_float, fuel_range),
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_effective_steering,      float, store_float, steering),
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_odometer,                float, store_float, odometer),
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_local_linear_acceleration, fvector, store_fvector, accel_x),
        NUM(SCS_TELEMETRY_TRUCK_CHANNEL_world_placement,         dplacement, store_heading, truck_heading),
        FLAG(SCS_TELEMETRY_TRUCK_CHANNEL_lblinker,                   EBB_B_LBLINKER),
        FLAG(SCS_TELEMETRY_TRUCK_CHANNEL_rblinker,                   EBB_B_RBLINKER),
        FLAG(SCS_TELEMETRY_TRUCK_CHANNEL_light_lblinker,             EBB_B_LIGHT_LBLINKER),
        FLAG(SCS_TELEMETRY_TRUCK_CHANNEL_light_rblinker,             EBB_B_LIGHT_RBLINKER),
        FLAG(SCS_TELEMETRY_TRUCK_CHANNEL_hazard_warning,             EBB_B_HAZARD),
        FLAG(SCS_TELEMETRY_TRUCK_CHANNEL_light_beacon,               EBB_B_BEACON),
        FLAG(SCS_TELEMETRY_TRUCK_CHANNEL_light_parking,              EBB_B_PARKING_LIGHTS),
        FLAG(SCS_TELEMETRY_TRUCK_CHANNEL_light_low_beam,             EBB_B_LOW_BEAM),
        FLAG(SCS_TELEMETRY_TRUCK_CHANNEL_light_high_beam,            EBB_B_HIGH_BEAM),
        FLAG(SCS_TELEMETRY_TRUCK_CHANNEL_wipers,                     EBB_B_WIPERS),
        FLAG(SCS_TELEMETRY_TRUCK_CHANNEL_parking_brake,              EBB_B_PARKING_BRAKE),
        FLAG(SCS_TELEMETRY_TRUCK_CHANNEL_engine_enabled,             EBB_B_ENGINE_ENABLED),
        FLAG(SCS_TELEMETRY_TRUCK_CHANNEL_brake_air_pressure_warning, EBB_B_AIR_WARNING),
        FLAG(SCS_TELEMETRY_TRUCK_CHANNEL_oil_pressure_warning,       EBB_B_OIL_PRESSURE_WARNING),
        FLAG(SCS_TELEMETRY_TRUCK_CHANNEL_water_temperature_warning,  EBB_B_WATER_TEMP_WARNING),
        FLAG(SCS_TELEMETRY_TRUCK_CHANNEL_battery_voltage_warning,    EBB_B_BATTERY_WARNING),
        FLAG(SCS_TELEMETRY_TRUCK_CHANNEL_motor_brake,                EBB_B_MOTOR_BRAKE),
        FLAG(SCS_TELEMETRY_TRUCK_CHANNEL_differential_lock,          EBB_B_DIFF_LOCK),
        FLAG(SCS_TELEMETRY_TRUCK_CHANNEL_lift_axle,                  EBB_B_LIFT_AXLE),
        FLAG(SCS_TELEMETRY_TRUCK_CHANNEL_trailer_lift_axle,          EBB_B_TRAILER_LIFT_AXLE),
        FLAG(SCS_TELEMETRY_TRUCK_CHANNEL_fuel_warning,               EBB_B_FUEL_WARNING),
        FLAG(SCS_TELEMETRY_TRUCK_CHANNEL_brake_air_pressure_emergency, EBB_B_AIR_EMERGENCY),
    };
#undef NUM
#undef FLAG

    const scs_u32_t F = SCS_TELEMETRY_CHANNEL_FLAG_no_value;
    for (const channel_t &c : channels) {
        const scs_result_t r = p->register_for_channel(c.name, SCS_U32_NIL, c.type, F, c.cb, c.ctx);
        if (r != SCS_RESULT_ok) {
            /* Missing channel: its valid bit stays 0 and the UI shows "—". */
            log_line(SCS_LOG_TYPE_warning, "Channel %s not available (%d)", c.name, r);
        }
    }

    /* First trailer: "trailer.0.connected" per the multi-trailer naming in
       scssdk_telemetry_trailer_common_channels.h; fall back to the legacy name. */
    scs_context_t trailer_ctx = reinterpret_cast<scs_context_t>(static_cast<intptr_t>(EBB_B_TRAILER_CONNECTED));
    if (p->register_for_channel("trailer.0.connected", SCS_U32_NIL, SCS_VALUE_TYPE_bool, F, store_bool, trailer_ctx) != SCS_RESULT_ok &&
        p->register_for_channel(SCS_TELEMETRY_TRAILER_CHANNEL_connected, SCS_U32_NIL, SCS_VALUE_TYPE_bool, F, store_bool, trailer_ctx) != SCS_RESULT_ok) {
        log_line(SCS_LOG_TYPE_warning, "Trailer connected channel not available");
    }
    if (p->register_for_channel("trailer.0.world.placement", SCS_U32_NIL, SCS_VALUE_TYPE_dplacement, F, store_heading, &b_trailer_heading) != SCS_RESULT_ok &&
        p->register_for_channel(SCS_TELEMETRY_TRAILER_CHANNEL_world_placement, SCS_U32_NIL, SCS_VALUE_TYPE_dplacement, F, store_heading, &b_trailer_heading) != SCS_RESULT_ok) {
        log_line(SCS_LOG_TYPE_warning, "Trailer placement channel not available");
    }

    log_line(SCS_LOG_TYPE_message, "Initialized");
    return SCS_RESULT_ok;
}

SCSAPI_VOID scs_telemetry_shutdown(void)
{
    close_shm();
    log_line(SCS_LOG_TYPE_message, "Shut down");
    g_game_log = NULL;
}

BOOL APIENTRY DllMain(HMODULE, DWORD, LPVOID)
{
    return TRUE;
}
