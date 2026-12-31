/* The tests of everything in Lookout that has no window: the JSON reader, the state and the
   events, the conversation, the past, the strip's layout. Given this folder as its argument;
   exits with 1 if anything is not as it should be. */

#include "../causes.h"
#include "../json.h"
#include "../picture.h"
#include "../plot.h"
#include "../session.h"
#include "../state.h"
#include "../strip.h"
#include "../titlebar.h"
#include "../trace.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static int checks, faults;

#define CHECK(is) check((is), #is, __LINE__)

static void check(bool is, const char *what, int line)
{
    checks++;
    if (!is) {
        faults++;
        printf("tests.c:%d: not so: %s\n", line, what);
    }
}

static bool near_to(double a, double b)
{
    return fabs(a - b) < 1e-6;
}

static json *parse(const char *text)
{
    return json_parse(text, strlen(text));
}

/* ------------------------------------------------------------------ the reader */

static bool reads(const char *text)
{
    json *v = parse(text);
    bool good = v != NULL;
    json_free(v);
    return good;
}

static void test_reader(void)
{
    json *v = parse(" {\"a\": [1, -2.5e1, true, null, \"x\\n\\u00e9\\ud83d\\ude00\"], \"b\": {}} ");
    const json *a = json_get_array(v, "a");
    CHECK(json_count(a) == 5);
    if (json_count(a) == 5) {
        CHECK(a->item[0]->number == 1);
        CHECK(a->item[1]->number == -25);
        CHECK(json_is(a->item[2], JSON_TRUE));
        CHECK(json_is(a->item[3], JSON_NULL));
        CHECK(json_is_text(a->item[4], "x\n\xC3\xA9\xF0\x9F\x98\x80"));
    }
    CHECK(json_is(json_get(v, "b"), JSON_OBJECT));
    CHECK(json_get(v, "c") == NULL);
    CHECK(json_get(NULL, "c") == NULL);
    json_free(v);

    v = parse("[\"\\ud83d\", \"\\u0000\", \"\\ud83d\\u0041\"]");
    CHECK(json_count(v) == 3);
    if (json_count(v) == 3) {
        CHECK(json_is_text(v->item[0], "\xEF\xBF\xBD"));        /* half of a pair */
        CHECK(json_is_text(v->item[1], "\xEF\xBF\xBD"));        /* a NUL */
        CHECK(json_is_text(v->item[2], "\xEF\xBF\xBD" "A"));
    }
    json_free(v);

    CHECK(reads("0") && reads("[]") && reads("-0.5E+2") && reads("\"\""));
    static const char *const BAD[] = { "", "{", "[1,]", "[1 2]", "{\"a\"}", "{\"a\":}", "{a:1}", "01", "1.", "-",
                                       "\"", "\"\\\"", "\"\\x\"", "\"\\u12\"", "\"\n\"", "tru", "NaN", "1 1", "[1]]" };
    for (size_t i = 0; i < sizeof BAD / sizeof *BAD; i++) {
        if (reads(BAD[i]))
            printf("read and should not be: %s\n", BAD[i]);
        CHECK(!reads(BAD[i]));
    }
    char deep[400];
    memset(deep, '[', 200);
    memset(deep + 200, ']', 200);
    CHECK(json_parse(deep, sizeof deep) == NULL);
}

/* ------------------------------------------------------------------ the session and the state */

static char sent[16][200];
static int sends;

static void catch_sent(void *to, const char *message)
{
    (void)to;
    if (sends < 16)
        snprintf(sent[sends], sizeof sent[0], "%s", message);
    sends++;
}

static bool last_sent(const char *has)
{
    return sends > 0 && sends <= 16 && strstr(sent[sends - 1], has) != NULL;
}

static bool hear(session *s, const char *message, double now)
{
    return session_message(s, message, strlen(message), now);
}

static char *file_text(const char *folder, const char *name)
{
    char path[1024];
    snprintf(path, sizeof path, "%s/%s", folder, name);
    FILE *f = fopen(path, "rb");
    if (!f) {
        printf("cannot read %s\n", path);
        exit(2);
    }
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    char *text = json_room(NULL, (size_t)n + 1);
    n = (long)fread(text, 1, (size_t)n, f);
    text[n] = 0;
    fclose(f);
    return text;
}

/* A copy of exactly its length, so that the address sanitizer sees a byte read past its end. */
static bool reads_exactly(const char *text, size_t length)
{
    char *copy = json_room(NULL, length);
    memcpy(copy, text, length);
    json *v = json_parse(copy, length);
    bool good = v != NULL;
    json_free(v);
    free(copy);
    return good;
}

static bool reads_nested(int deep)
{
    char text[400];
    memset(text, '[', (size_t)deep);
    memset(text + deep, ']', (size_t)deep);
    return reads_exactly(text, 2 * (size_t)deep);
}

/* The reader at its limits (the review of 0.21.2, LK-6). */
static void test_the_reader_s_limits(const char *folder)
{
    /* Every message cut short at every byte is none. */
    static const char *const FILES[] = { "messages.jsonl", "recorded.jsonl" };
    for (int f = 0; f < 2; f++) {
        char *text = file_text(folder, FILES[f]), *line = text;
        int read = 0, cut = 0;
        for (char *end; (end = strchr(line, '\n')) != NULL; line = end + 1) {
            size_t length = (size_t)(end - line);
            read += reads_exactly(line, length);
            for (size_t n = 0; n < length; n++)
                cut += reads_exactly(line, n);
        }
        CHECK(read >= 5 && cut == 0);
        free(text);
    }
    /* A number of 63 characters is read, and a longer one is not. */
    char digits[66];
    memset(digits, '1', sizeof digits);
    digits[1] = '.';
    CHECK(reads_exactly(digits, 63) && !reads_exactly(digits, 64) && !reads_exactly(digits, 65));
    /* None is infinite; one too small is nothing. */
    CHECK(!reads("1e999") && !reads("[-1e999]") && reads("1e308") && reads("1e-999"));
    CHECK(reads_nested(65) && !reads_nested(66));
    /* Bytes that are no UTF-8 are carried along: what paints them shows them as it can. */
    json *v = parse("[\"a\xFF\xC3\"]");
    CHECK(json_count(v) == 1 && json_is_text(v->item[0], "a\xFF\xC3"));
    json_free(v);
    /* A name said twice: the first is found, and the first is replaced. */
    v = parse("{\"a\": 1, \"a\": 2}");
    CHECK(json_count(v) == 2 && json_get_number(v, "a", 0) == 1);
    json_put(v, "a", json_new_number(3));
    CHECK(json_count(v) == 2 && json_get_number(v, "a", 0) == 3 && v->item[1]->number == 2);
    json_free(v);
}

/* Hear the first `most` lines of the recorded messages. */
static void hear_recorded(session *s, const char *folder, int most)
{
    char *text = file_text(folder, "messages.jsonl"), *line = text;
    for (int i = 0; i < most && *line; i++) {
        char *end = line + strcspn(line, "\r\n");
        CHECK(session_message(s, line, (size_t)(end - line), 1004));
        line = end + strspn(end, "\r\n");
    }
    free(text);
}

static void test_the_state_is_the_python_monitor_s(const char *folder)
{
    session s;
    session_begin(&s, catch_sent, NULL);
    session_opened(&s, 1000);
    hear_recorded(&s, folder, 100);
    CHECK(s.live && s.seq == 5);
    char *text = file_text(folder, "state.json");
    json *expected = parse(text);
    CHECK(expected != NULL);
    CHECK(json_same(s.state, expected, 1e-6));
    free(text);
    json_free(expected);

    const json *job = json_get_array(s.state, "jobs")->item[0];
    CHECK(state_waiting(job) == 6);
    CHECK(near_to(state_clock(s.state, job, "for", 1010.5, -1), 70));
    CHECK(state_clock(s.state, job, "ends_in", 1010.5, -1) == -1);
    const json *service = json_get_array(s.state, "services")->item[0];
    CHECK(near_to(state_clock(s.state, service, "ends_in", 1013.5, -1), 20));   /* 30 at 1003.5 */
    CHECK(state_clock(s.state, service, "ends_in", 2000, -1) == 0);
    session_lost(&s);
    CHECK(s.state == NULL && !s.live);
}

static void test_the_conversation(void)
{
    session s;
    session_begin(&s, catch_sent, NULL);
    sends = 0;
    session_tick(&s, 5);
    CHECK(sends == 0);                                  /* nobody is there to ask */
    session_opened(&s, 10);
    CHECK(sends == 1 && last_sent("\"v\": \"0.21\""));
    CHECK(hear(&s, "{\"t\": \"state\", \"seq\": 1, \"at\": 1002, \"spec\": \"0.14\", \"used\": 2}", 1002));
    CHECK(s.live && sends == 2 && last_sent("\"history\"") && last_sent("\"from\": 405,"));
    CHECK(!last_sent("earlier"));                       /* a Warden with no store */
    CHECK(hear(&s, "{\"t\": \"events\", \"seq\": 2, \"events\": [{\"e\": \"lanes\", \"used\": 3, \"at\": 1003}]}", 1003));
    CHECK(json_get_number(s.state, "used", 0) == 3 && s.used.used == 3);
    CHECK(!hear(&s, "not a message", 1003));
    CHECK(!hear(&s, "{\"t\": \"later\"}", 1003));

    /* A batch is missing: the state is asked for again, and what comes before it is not used. */
    CHECK(!hear(&s, "{\"t\": \"events\", \"seq\": 4, \"events\": [{\"e\": \"lanes\", \"used\": 9}]}", 1004));
    CHECK(!s.live && sends == 3 && last_sent("\"watch\""));
    CHECK(!hear(&s, "{\"t\": \"events\", \"seq\": 5, \"events\": [{\"e\": \"lanes\", \"used\": 9}]}", 1004));
    CHECK(json_get_number(s.state, "used", 0) == 3 && sends == 3);
    CHECK(hear(&s, "{\"t\": \"state\", \"seq\": 6, \"at\": 1005, \"spec\": \"0.14\", \"used\": 1}", 1005));
    CHECK(s.live && s.seq == 6);
    CHECK(hear(&s, "{\"t\": \"events\", \"seq\": 7, \"events\": [{\"e\": \"warden\", \"exiting\": true}]}", 1006));
    CHECK(s.exiting);
    session_lost(&s);

    /* A Warden that speaks only an older version is asked in that, and not for the past. */
    sends = 0;
    session_opened(&s, 2000);
    CHECK(!s.exiting);
    CHECK(!hear(&s, "{\"t\": \"no\", \"why\": \"x\", \"speaks\": [\"0.12\"]}", 2000));
    CHECK(sends == 2 && last_sent("\"v\": \"0.12\""));
    CHECK(hear(&s, "{\"t\": \"state\", \"seq\": 1, \"at\": 2000, \"spec\": \"0.12\", \"used\": 2}", 2000));
    CHECK(s.live && sends == 2);
    CHECK(!hear(&s, "{\"t\": \"no\", \"why\": \"no such request\"}", 2001));
    CHECK(s.live && sends == 2);
    session_lost(&s);

    /* One that speaks none of them, or that answers once, is asked again each second. */
    sends = 0;
    session_opened(&s, 3000);
    CHECK(!hear(&s, "{\"t\": \"no\", \"why\": \"x\", \"speaks\": [\"1.0\"]}", 3000));
    CHECK(sends == 2 && last_sent("\"once\": true"));
    /* Refused as asked once too: not asked again at once, in a loop at the pipe's speed (LO-9). */
    CHECK(!hear(&s, "{\"t\": \"no\", \"why\": \"x\"}", 3000));
    CHECK(sends == 2);
    session_tick(&s, 3005);
    CHECK(sends == 2);                                  /* it has not answered yet */
    CHECK(hear(&s, "{\"t\": \"state\", \"used\": 2}", 3005));
    CHECK(!s.live && near_to(json_get_number(s.state, "at", 0), 3005));
    session_tick(&s, 3005.5);
    CHECK(sends == 3);                                  /* asked for last at 3000 */
    session_tick(&s, 3006);
    CHECK(sends == 3);
    session_lost(&s);

    /* An answer that cannot be read is said, and asked for again after SESSION_ANSWER; so is
       one that never comes. It was waited for as long as the connection lasted (LO-2). */
    sends = 0;
    CHECK(session_absent(&s) == NULL);                  /* no connection: no Warden is listening */
    session_opened(&s, 4000);
    CHECK(sends == 1 && strcmp(session_absent(&s), "Waiting for Warden's answer") == 0);
    CHECK(!hear(&s, "{\"t\": \"state\", \"seq\": 1, \"expect\": NaN}", 4000));
    CHECK(strcmp(session_absent(&s), "Warden's answer could not be read") == 0);
    session_tick(&s, 4000 + SESSION_ANSWER - 1);
    CHECK(sends == 1);
    session_tick(&s, 4000 + SESSION_ANSWER);
    CHECK(sends == 2 && last_sent("\"watch\"") && strcmp(session_absent(&s), "Waiting for Warden's answer") == 0);
    session_tick(&s, 4000 + 2 * SESSION_ANSWER);
    CHECK(sends == 3);                                  /* nothing came: asked again */
    CHECK(hear(&s, "{\"t\": \"state\", \"seq\": 1, \"at\": 4021, \"spec\": \"0.12\", \"used\": 2}", 4021));
    CHECK(s.live && session_absent(&s) == NULL);
    session_tick(&s, 4021 + SESSION_PING - 1);
    CHECK(sends == 3);                                  /* a live watch is asked nothing */
    /* It is pinged every SESSION_PING; with no word for SESSION_QUIET that is said (LO-4). */
    session_tick(&s, 4021 + SESSION_PING);
    CHECK(sends == 4 && last_sent("\"ping\"") && session_unheard(&s, 4021 + SESSION_PING) == 0);
    CHECK(near_to(session_unheard(&s, 4021 + SESSION_QUIET + 3), SESSION_QUIET + 3));
    CHECK(!hear(&s, "{\"t\": \"pong\", \"key\": \"alive\"}", 4021 + SESSION_QUIET + 3));
    CHECK(session_unheard(&s, 4021 + SESSION_QUIET + 4) == 0);
    session_lost(&s);
    CHECK(session_unheard(&s, 9999) == 0);
}

/* Random watches, made by Warden's own difference and applied by the Python monitor
   (generate.py, run by the job before this): Lookout holds the same state after every batch
   (the review of 0.17.2, LO-5). */
static void test_generated_watches(const char *path)
{
    FILE *f = fopen(path, "rb");
    CHECK(f != NULL);
    if (!f)
        return;
    static char line[1 << 20];
    session s;
    int compared = 0, differ = 0;
    session_begin(&s, catch_sent, NULL);
    while (fgets(line, sizeof line, f)) {
        size_t n = strcspn(line, "\r\n");
        json *m = json_parse(line, n);
        if (json_is_text(json_get(m, "t"), "begin")) {
            session_lost(&s);
            session_opened(&s, 1000);
        } else if (json_is_text(json_get(m, "t"), "expect")) {
            compared++;
            if (!json_same(s.state, json_get(m, "state"), 1e-6) && differ++ < 3)
                printf("generated watch: the states differ at comparison %d\n", compared);
        } else {
            session_message(&s, line, n, json_get_number(m, "at", 1000));
        }
        json_free(m);
    }
    fclose(f);
    session_lost(&s);
    past_free(&s.past);
    CHECK(compared >= 1000 && differ == 0);
}

/* ------------------------------------------------------------------ the past */

static void test_the_past(void)
{
    trace t;
    trace_clear(&t);
    CHECK(trace_mean(&t, TRACE_STEPS - 1, 1002) == 0);
    trace_begin(&t, 1002, 4);
    CHECK(trace_from(1002) == 405);
    trace_say(&t, 1004, 1);
    /* The steps of five seconds before 1002: 2 lanes from 995, 4 from 1000. The answer comes
       when something has been said since, and leaves that as it is. */
    json *h = parse("{\"t\": \"history\", \"from\": 405, \"to\": 1002, \"step\": 5, \"steps\": 120,"
                    " \"jobs\": [{\"first\": 118, \"lanes\": [2, 3]}], \"services\": [{\"first\": 119, \"lanes\": [1]}]}");
    trace_past(&t, h);
    json_free(h);
    CHECK(near_to(trace_mean(&t, 119, 1004.5), (4 * 2 + 4 * 2 + 1 * 0.5) / 4.5));
    CHECK(near_to(trace_mean(&t, 118, 1004.5), 2));
    CHECK(near_to(trace_mean(&t, 117, 1004.5), 0));
    /* A step on, the same steps stand one place further back. */
    CHECK(near_to(trace_mean(&t, 118, 1006), (4 * 2 + 4 * 2 + 1 * 1) / 5.0));
    CHECK(near_to(trace_mean(&t, 119, 1006), 1));
    /* A long time with nothing said is at the last count all through. */
    trace_say(&t, 9000, 7);
    CHECK(near_to(trace_mean(&t, 0, 9000), 1) && near_to(trace_mean(&t, 118, 9000), 1));

    /* Warden's step may be longer: here ten seconds, of 2 lanes and then of 6. */
    trace_clear(&t);
    trace_begin(&t, 1000, 0);
    h = parse("{\"from\": 980, \"step\": 10, \"jobs\": [{\"first\": 0, \"lanes\": [2, 6]}]}");
    trace_past(&t, h);
    json_free(h);
    CHECK(near_to(trace_mean(&t, 118, 1000), 6) && near_to(trace_mean(&t, 117, 1000), 6));
    CHECK(near_to(trace_mean(&t, 116, 1000), 2) && near_to(trace_mean(&t, 115, 1000), 2));
    CHECK(near_to(trace_mean(&t, 114, 1000), 0));
}

/* ------------------------------------------------------------------ the strip */

static int count_letters(void *with, font_name font, const char *text)
{
    (void)with;
    (void)font;
    return 6 * (int)strlen(text);
}

static const shape *text_shape(const picture *p, const char *text)
{
    for (size_t i = 0; i < p->count; i++)
        if (p->shape[i].kind == SHAPE_TEXT && strcmp(p->shape[i].text, text) == 0)
            return &p->shape[i];
    return NULL;
}

static bool is_box(const shape *s, int x, int y, int w, int h)
{
    return s && s->at.x == x && s->at.y == y && s->at.w == w && s->at.h == h;
}

static bool tip_has(const picture *p, int x, int y, const char *text)
{
    const shape *s = picture_tip_at(p, x, y);
    return s && strstr(s->tip, text);
}

static void test_the_strip(const char *folder)
{
    session s;
    picture p = { 0 };
    session_begin(&s, catch_sent, NULL);
    strip_wants w = { NULL, &s.used, 1004, STRIP_WIDTH, STRIP_HEIGHT, 96, &THEME_LIGHT, count_letters, NULL };
    strip_layout(&p, &w);
    CHECK(p.count == 2 && text_shape(&p, "No Warden is listening"));

    session_opened(&s, 1000);
    hear_recorded(&s, folder, 3);
    w.state = s.state;
    strip_layout(&p, &w);
    /* Five lanes in use of four: J-1 on 1 and 2, the service on 3, J-2's build on 4 and 5. */
    CHECK(text_shape(&p, "5/4") && text_shape(&p, "6 waiting") == NULL);
    CHECK(text_shape(&p, "J-1 2 (+3)") && text_shape(&p, "J-2 2"));
    CHECK(text_shape(&p, "s") != NULL);
    CHECK(tip_has(&p, 10, 40, "t/b, 14 s of about 20 s"));
    CHECK(tip_has(&p, 340, 40, "Lane 5\nJ-2") && tip_has(&p, 340, 40, "a lane more for build"));

    session_lost(&s);
    session_opened(&s, 1000);
    hear_recorded(&s, folder, 4);
    w.state = s.state;
    strip_layout(&p, &w);
    /* Three of four, lane 3 free: a frame, and no label. The cells share 346 dots, 2 of each a gap. */
    CHECK(text_shape(&p, "3/4") && text_shape(&p, "6 waiting"));
    CHECK(is_box(text_shape(&p, "2"), 267, 32, 85, 20));        /* J-2 is on lane 4 */
    CHECK(is_box(text_shape(&p, "1"), 8, 32, 84, 20));
    CHECK(tip_has(&p, 185, 40, "Lane 3 is free"));
    CHECK(tip_has(&p, 12, 95, "waits for desk, held by toy:build"));
    for (size_t i = 0; i < p.count; i++) {
        const box *b = &p.shape[i].at;
        CHECK(b->w >= 0 && b->h >= 0 && b->x >= 0 && b->y >= 0 && b->x + b->w <= w.width && b->y + b->h <= w.height);
    }

    /* What is wrong with a job, and with the history, is shown: Warden said it, and the window
       drew none of it (the review of 0.17.2, LO-4). */
    json *one = json_get(s.state, "jobs")->item[0];
    json_put(one, "connected", json_new(JSON_FALSE));
    json_put(one, "silent", json_new_number(40));
    json *store = json_new(JSON_OBJECT);
    json_put(store, "why", json_new_string("the disk is full"));
    json_put(s.state, "store", store);
    strip_layout(&p, &w);
    bool marked = false;
    for (size_t i = 0; i < p.count; i++)
        marked = marked || strncmp(p.shape[i].text, "! J-1 ", 6) == 0;
    CHECK(marked);
    CHECK(tip_has(&p, 12, 95, "its connection has gone") && tip_has(&p, 12, 95, "its Drover has said nothing for"));
    CHECK(text_shape(&p, "! history not written") != NULL);
    json_put(one, "connected", json_new(JSON_TRUE));
    json_put(one, "silent", json_new(JSON_NULL));
    json_put(s.state, "store", json_new(JSON_NULL));
    strip_layout(&p, &w);
    CHECK(!tip_has(&p, 12, 95, "its connection") && text_shape(&p, "! history not written") == NULL);
    w.unheard = 12;
    strip_layout(&p, &w);
    CHECK(text_shape(&p, "! no word from Warden for 12 s") != NULL);
    w.unheard = 0;

    /* In the window the top line is in the titlebar, between the icon and the buttons, and the
       rest is as far below it as below the line of its own. */
    strip_wants titled = w;
    titled.head = (box){ 32, 0, 248, 32 };
    titled.height = w.height - 32 + 32 + 6;
    strip_layout(&p, &titled);
    const shape *count = text_shape(&p, "3/4");
    CHECK(count && count->at.x == 32 && count->at.y == 0 && count->at.h == 32);
    const shape *waiting = text_shape(&p, "6 waiting");
    CHECK(waiting && waiting->at.y == 0 && waiting->at.x + waiting->at.w == 280);
    CHECK(is_box(text_shape(&p, "1"), 8, 38, 84, 20));
    CHECK(tip_has(&p, 185, 46, "Lane 3 is free") && tip_has(&p, 12, 101, "waits for desk, held by toy:build"));
    CHECK(tip_has(&p, 40, 16, "Lanes in use, of the budget"));
    /* The titlebar has its own colours: its ground across the whole width, the head in its ink,
       the rest as it was. */
    CHECK(count->colour == THEME_LIGHT.ink && p.shape[1].kind == SHAPE_TEXT);
    unsigned lane = text_shape(&p, "1")->colour;
    theme caption = THEME_LIGHT;
    caption.surface = 0x0078D7;
    caption.ink = caption.soft = 0xFFFFFF;
    titled.caption = &caption;
    strip_layout(&p, &titled);
    CHECK(p.shape[1].kind == SHAPE_FILL && p.shape[1].colour == 0x0078D7 && is_box(&p.shape[1], 0, 0, titled.width, 32));
    count = text_shape(&p, "3/4");
    waiting = text_shape(&p, "6 waiting");
    CHECK(count && count->colour == 0xFFFFFF && waiting && waiting->colour == 0xFFFFFF);
    CHECK(text_shape(&p, "1") && text_shape(&p, "1")->colour == lane);
    titled.caption = NULL;
    titled.state = NULL;
    strip_layout(&p, &titled);
    const shape *none = text_shape(&p, "No Warden is listening");
    CHECK(none && none->at.y == 32 && none->at.y + none->at.h == titled.height - 8);

    /* Too narrow for both jobs: the rest is a count. */
    w.width = 140;
    strip_layout(&p, &w);
    CHECK(text_shape(&p, "1 more") && !text_shape(&p, "J-2 2"));
    picture_free(&p);
    session_lost(&s);
}

/* ------------------------------------------------------------------ the larger views */

/* What a Warden said while four toy jobs ran (record.py), and what Lookout makes of it. The
   last line is Warden's own count of the lanes in use. Returns that, for the caller to free. */
static json *hear_run(session *s, const char *folder, double *end)
{
    char *text = file_text(folder, "recorded.jsonl"), *line = text;
    json *counted = NULL;
    while (*line) {
        char *stop = line + strcspn(line, "\r\n");
        json *m = json_parse(line, (size_t)(stop - line));
        double at = json_get_number(m, "at", 0);
        session_message(s, line, (size_t)(stop - line), at);
        if (json_is_text(json_get(m, "t"), "state"))
            session_want(s, floor(at - 600));
        if (at > 0)
            *end = at;
        if (json_is_text(json_get(m, "key"), "check"))
            counted = m;
        else
            json_free(m);
        line = stop + strspn(stop, "\r\n");
    }
    free(text);
    return counted;
}

static double step_lanes(const json *entry, int step)
{
    const json *lanes = json_get(entry, "lanes");
    int i = step - (int)json_get_number(entry, "first", 0);
    return i >= 0 && i < (int)json_count(lanes) ? lanes->item[i]->number : 0;
}

static void test_what_held_lanes(const char *folder)
{
    session s;
    double end = 0;
    session_begin(&s, catch_sent, NULL);
    sends = 0;
    session_opened(&s, 0);
    json *counted = hear_run(&s, folder, &end);
    const past *p = &s.past;
    CHECK(counted && s.live && !p->waiting && p->jobs == 4);
    CHECK(sends == 3 && last_sent("\"units1\"") && last_sent("\"what\": \"units\""));

    /* Every job in every step has the lanes that Warden counted, to what it rounds away. The
       last step reaches over the end of the stretch that was asked for. A block and a service's
       lanes begin and end with a batch, so either end may be a quarter of a second late. */
    const json *jobs = json_get(counted, "jobs"), *services = json_get(counted, "services");
    double from = json_get_number(counted, "from", 0), to = json_get_number(counted, "to", 0);
    int steps = (int)json_get_number(counted, "steps", 0), off = 0, some = 0;
    double late = 0;            /* lane-seconds */
    CHECK(steps > 20 && json_count(jobs) == 4 && json_count(services) == 1);
    for (int i = 0; i < steps; i++) {
        double lo = from + i * 0.5, hi = lo + 0.5 < to ? lo + 0.5 : to;
        for (int n = 0; n < p->jobs && hi > lo; n++) {
            double theirs = -1, mine = past_held(p, n, lo, hi) / (hi - lo);
            for (size_t k = 0; k < json_count(jobs); k++)
                if (json_is_text(json_get(jobs->item[k], "job"), p->job[n].id))
                    theirs = step_lanes(jobs->item[k], i);
            some += mine > 0.5;
            if (fabs(theirs - mine) > 0.011 && strcmp(p->job[n].name, "toy:beta") == 0) {
                late += fabs(theirs - mine) * (hi - lo);
            } else if (fabs(theirs - mine) > 0.011) {
                off++;
                printf("%s, step %d: Warden says %.2f, here %.4f\n", p->job[n].id, i, theirs, mine);
            }
        }
        if (hi > lo && fabs(step_lanes(services->item[0], i) - past_held(p, -1, lo, hi) / (hi - lo)) > 0.011)
            late += fabs(step_lanes(services->item[0], i) - past_held(p, -1, lo, hi) / (hi - lo)) * (hi - lo);
    }
    CHECK(off == 0 && late <= 2 * 0.25 * 2 + 2 * 0.25 && some > 20);
    json_free(counted);

    int failed = 0, inside = 0, tokens = 0, blocks = 0, run = 0;
    for (size_t i = 0; i < p->count; i++) {
        const held *h = &p->item[i];
        failed += h->failed;
        inside += h->inside;
        tokens += h->kind == HELD_TOKEN;
        blocks += h->kind == HELD_BLOCK;
        run += h->to == INFINITY;
    }
    CHECK(failed == 1 && inside == 6 && tokens == 2 && blocks == 1 && run == 0);
    /* 14, 6 and 5 units, a tool, its two lanes more, a block and a service's lane. */
    CHECK(p->count == 14 + 6 + 5 + 1 + 2 + 1 + 1);

    picture pic = { 0 };
    stretch time = { .span = 60, .to = end, .still = true };
    plot_wants w = { s.state, p, false, &time, end + 100, 900, 460, 96, &THEME_DARK, count_letters, NULL };
    box plot = lanes_layout(&pic, &w);
    CHECK(plot.w > 400 && plot.h > 300);
    for (size_t i = 0; i < pic.count; i++) {
        const box *b = &pic.shape[i].at;
        CHECK(b->w >= 0 && b->h >= 0 && b->x >= 0 && b->y >= 0 && b->x + b->w <= w.width && b->y + b->h <= w.height);
    }
    /* The unit that failed says so under the mouse, wherever it was; so does a lane more. */
    char tip[512];
    bool said = false, more = false;
    for (int x = plot.x; x < plot.x + plot.w; x++) {
        for (int row = 0; row < 5; row++) {
            lanes_tip(tip, sizeof tip, &w, plot, x, plot.y + plot.h * row / 5 + 5);
            said = said || (strstr(tip, "p/u5") && strstr(tip, "failed"));
            more = more || strstr(tip, "a lane more for tool") != NULL;
        }
    }
    CHECK(said && more);

    plot = chart_layout(&pic, &w);
    CHECK(plot.w > 400 && plot.h > 100);
    for (size_t i = 0; i < pic.count; i++) {
        const box *b = &pic.shape[i].at;
        CHECK(b->w >= 0 && b->h >= 0 && b->x >= 0 && b->y >= 0 && b->x + b->w <= w.width && b->y + b->h <= w.height);
    }
    CHECK(text_shape(&pic, "lane-time") && text_shape(&pic, "0 of 4 lanes"));      /* a time before now */
    picture_free(&pic);

    /* With no view that draws it, nothing is kept. */
    session_want_none(&s);
    CHECK(!s.past.on && s.past.count == 0);
    past_free(&s.past);
    session_lost(&s);
}

/* How many pixels of a colour a column of the picture has, whatever lies over them. */
static int column_of(const picture *p, int x, unsigned colour)
{
    int high = 0;
    for (size_t i = 0; i < p->count; i++) {
        const shape *s = &p->shape[i];
        if (s->kind == SHAPE_FILL && s->colour == colour && x >= s->at.x && x < s->at.x + s->at.w)
            high += s->at.h;
    }
    return high;
}

static int count_kind(const picture *p, shape_kind kind, unsigned colour)
{
    int n = 0;
    for (size_t i = 0; i < p->count; i++)
        n += p->shape[i].kind == kind && p->shape[i].colour == colour;
    return n;
}

/* A lane's cell in the compact strip shows the last two digits of its job's number. */
static void test_a_strip_cell_shows_two_digits(void)
{
    session s;
    picture p = { 0 };
    session_begin(&s, catch_sent, NULL);
    session_opened(&s, 1000);
    CHECK(hear(&s, "{\"t\": \"state\", \"seq\": 1, \"at\": 1000, \"spec\": \"0.16\", \"budget\": 4, \"used\": 3, \"jobs\": ["
                   "{\"id\": \"J-854\", \"name\": \"t:a\", \"lanes\": 1, \"grants\": [{\"k\": 1, \"unit\": \"a-long-name\","
                   " \"rows\": [1], \"for\": 2}]},"
                   "{\"id\": \"J-805\", \"name\": \"t:b\", \"lanes\": 1, \"grants\": [{\"k\": 1, \"unit\": \"b-long-name\","
                   " \"rows\": [2], \"for\": 2}]},"
                   "{\"id\": \"J-7\", \"name\": \"t:c\", \"lanes\": 1, \"grants\": [{\"k\": 1, \"unit\": \"c-long-name\","
                   " \"rows\": [3], \"for\": 2}]}]}", 1000));
    strip_wants strip = { s.state, &s.used, 1000, STRIP_WIDTH, STRIP_HEIGHT, 96, &THEME_LIGHT, count_letters, NULL, &s.colours };
    strip_layout(&p, &strip);
    CHECK(text_shape(&p, "54") && text_shape(&p, "05") && text_shape(&p, "7"));
    CHECK(text_shape(&p, "854") == NULL && text_shape(&p, "805") == NULL);
    past_free(&s.past);
    session_lost(&s);
    picture_free(&p);
}

/* The brake (the owner, 2026-12-20): the free lanes it holds back are dotted on the strip,
   each with a tip that says why; with it off, or from a Warden that says nothing of it, they
   are plain frames. */
static void test_the_brake_dots_the_free_lanes(void)
{
    session s;
    picture p = { 0 };
    unsigned line = THEME_LIGHT.line;
    session_begin(&s, catch_sent, NULL);
    session_opened(&s, 1000);
    CHECK(hear(&s, "{\"t\": \"state\", \"seq\": 1, \"at\": 1000, \"spec\": \"0.24\", \"budget\": 4, \"used\": 1,"
                   " \"brake\": {\"at\": 14, \"below\": 13, \"after\": 2, \"on\": true, \"held\": 3}, \"jobs\": ["
                   "{\"id\": \"J-1\", \"name\": \"t:a\", \"lanes\": 1, \"grants\": [{\"k\": 1, \"unit\": \"u\","
                   " \"rows\": [2], \"for\": 2}]}]}", 1000));
    strip_wants strip = { s.state, &s.used, 1000, STRIP_WIDTH, STRIP_HEIGHT, 96, &THEME_LIGHT, count_letters, NULL, &s.colours };
    strip_layout(&p, &strip);
    CHECK(count_kind(&p, SHAPE_DOTS, line) == 3 && count_kind(&p, SHAPE_FRAME, line) == 0);
    CHECK(tip_has(&p, 10, 40, "Lane 1 is free, and held back"));
    CHECK(tip_has(&p, 340, 40, "Lane 4 is free, and held back"));
    /* A lanes event lets it go. */
    CHECK(hear(&s, "{\"t\": \"events\", \"seq\": 2, \"at\": 1001, \"events\": [{\"e\": \"lanes\", \"at\": 1001,"
                   " \"brake\": {\"at\": 14, \"below\": 13, \"after\": 2, \"on\": false, \"held\": 0}}]}", 1001));
    strip.state = s.state;
    strip_layout(&p, &strip);
    CHECK(count_kind(&p, SHAPE_DOTS, line) == 0 && count_kind(&p, SHAPE_FRAME, line) == 3);
    CHECK(tip_has(&p, 10, 40, "Lane 1 is free") && !tip_has(&p, 10, 40, "held back"));
    /* Fewer held than free: only so many are dotted. */
    CHECK(hear(&s, "{\"t\": \"events\", \"seq\": 3, \"at\": 1002, \"events\": [{\"e\": \"lanes\", \"at\": 1002,"
                   " \"brake\": {\"at\": 14, \"below\": 13, \"after\": 2, \"on\": true, \"held\": 1}}]}", 1002));
    strip.state = s.state;
    strip_layout(&p, &strip);
    CHECK(count_kind(&p, SHAPE_DOTS, line) == 1 && count_kind(&p, SHAPE_FRAME, line) == 2);
    past_free(&s.past);
    session_lost(&s);
    picture_free(&p);
}

/* A unit that claims lanes and leaves them idle: the last of its rows, crossed out on the strip
   and hatched in the larger views. */
static void test_a_backstop(void)
{
    session s;
    picture p = { 0 };
    stretch time = { .span = 60 };
    char tip[512];
    unsigned one = THEME_LIGHT.series[0], two = THEME_LIGHT.series[1];
    session_begin(&s, catch_sent, NULL);
    session_opened(&s, 1000);
    CHECK(hear(&s, "{\"t\": \"state\", \"seq\": 1, \"at\": 1000, \"spec\": \"0.16\", \"budget\": 6, \"used\": 5, \"jobs\": ["
                   "{\"id\": \"J-1\", \"name\": \"t:perf\", \"lanes\": 4, \"grants\": [{\"k\": 1, \"unit\": \"perf\","
                   " \"rows\": [1, 3, 4, 5], \"backstop\": 3, \"for\": 20}]},"
                   "{\"id\": \"J-2\", \"name\": \"t:x\", \"lanes\": 1, \"grants\": [{\"k\": 1, \"unit\": \"u\","
                   " \"rows\": [2], \"for\": 20}]}]}", 1000));
    session_want(&s, 900);
    strip_wants strip = { s.state, &s.used, 1000, STRIP_WIDTH, STRIP_HEIGHT, 96, &THEME_LIGHT, count_letters, NULL, &s.colours };
    strip_layout(&p, &strip);
    CHECK(count_kind(&p, SHAPE_CROSS, one) == 3 && count_kind(&p, SHAPE_CROSS, two) == 0);
    /* Its lane that works is filled, and so is its mark in the line below. */
    CHECK(count_kind(&p, SHAPE_FILL, one) == 2 && count_kind(&p, SHAPE_FILL, two) == 2);
    CHECK(tip_has(&p, 10, 40, "Lane 1\nJ-1  t:perf\nperf, 20 s"));
    CHECK(tip_has(&p, 130, 40, "Lane 3\nJ-1  t:perf\nkept idle beside perf, 20 s"));
    CHECK(tip_has(&p, 10, 95, "4 lane(s), 3 kept idle, here for"));

    plot_wants w = { s.state, &s.past, false, &time, 1000, 900, 460, 96, &THEME_LIGHT, count_letters, NULL, &s.colours };
    box plot = lanes_layout(&p, &w);
    CHECK(count_kind(&p, SHAPE_HATCH, one) == 3 && count_kind(&p, SHAPE_HATCH, two) == 0);
    for (size_t i = 0; i < p.count; i++)
        CHECK(p.shape[i].kind != SHAPE_HATCH || p.shape[i].at.y > plot.y + plot.h / 6);     /* not on lane 1 */
    lanes_tip(tip, sizeof tip, &w, plot, plot.x + plot.w - 5, plot.y + plot.h * 5 / 12);
    CHECK(strstr(tip, "Lane 3\nJ-1  t:perf\nkept idle beside perf\n") != NULL);
    lanes_tip(tip, sizeof tip, &w, plot, plot.x + plot.w - 5, plot.y + 3);
    CHECK(strstr(tip, "kept idle") == NULL && strstr(tip, "perf") != NULL);

    /* In the chart the job's height is all it holds, and three quarters of it are hatched. */
    plot = chart_layout(&p, &w);
    int x = plot.x + plot.w - 5, a_lane = (int)(plot.h / (6 * 1.06)), hatched = 0;
    for (size_t i = 0; i < p.count; i++)
        if (p.shape[i].kind == SHAPE_HATCH && x >= p.shape[i].at.x && x < p.shape[i].at.x + p.shape[i].at.w)
            hatched += p.shape[i].at.h;
    CHECK(abs(hatched - 3 * a_lane) <= 4 && abs(column_of(&p, x, one) - a_lane) <= 2);
    CHECK(abs(column_of(&p, x, two) - a_lane) <= 2);
    chart_tip(tip, sizeof tip, &w, plot, x, plot.y + 5);
    CHECK(strstr(tip, "5 lanes in use\n4    J-1  t:perf, 3 kept idle\n1    J-2  t:x") != NULL);

    /* By an event and by a record of the past it is the same. Within a block, the block has
       the lanes, and the backstop is hatched out of it. */
    CHECK(hear(&s, "{\"t\": \"events\", \"seq\": 2, \"at\": 1001, \"events\": [{\"e\": \"go\", \"job\": \"J-2\", \"k\": 2,"
                   " \"unit\": \"v\", \"w\": 2, \"rows\": [6, 7], \"backstop\": 1, \"at\": 1001}]}", 1001));
    CHECK(state_idle(json_get_array(s.state, "jobs")->item[1]) == 1);
    CHECK(s.past.item[s.past.count - 1].idle == 1ULL << 6);
    CHECK(near_to(past_held(&s.past, 0, 990, 1000), 40));
    json *h = parse("{\"since\": 100, \"units\": ["
                "{\"job\": \"J-9\", \"name\": \"t:b\", \"block\": true, \"w\": 3, \"rows\": [1, 2, 3], \"from\": 950, \"to\": 970},"
                "{\"job\": \"J-9\", \"name\": \"t:b\", \"k\": 1, \"unit\": \"b\", \"w\": 3, \"backstop\": 2, \"rows\": [1, 2, 3],"
                " \"inside\": true, \"from\": 950, \"to\": 970}]}");
    past_answer(&s.past, h);
    json_free(h);
    w.now = 1001;
    plot = chart_layout(&p, &w);
    x = plot.x + plot.w * (960 - 941) / 60;
    chart_tip(tip, sizeof tip, &w, plot, x, plot.y + 5);
    CHECK(strstr(tip, "3 lanes in use\n3    J-9  t:b, 2 kept idle") != NULL);
    a_lane = (int)(plot.h / (6 * 1.06));
    CHECK(abs(column_of(&p, x, past_colour(&w, 2)) - a_lane) <= 2);
    past_free(&s.past);
    session_lost(&s);
    picture_free(&p);
}

/* The brake and the machine's load in the larger views (the owner, 2026-12-20): the free lanes it
   held back dotted, in the chart on top of what was in use and in the lanes view on the free rows;
   the load a line over the chart; both in the tips; and both from an answer about the past. */
static void test_the_brake_in_the_larger_views(void)
{
    session s;
    picture p = { 0 };
    stretch time = { .span = 60 };
    char tip[512];
    unsigned soft = THEME_LIGHT.soft;
    session_begin(&s, catch_sent, NULL);
    session_opened(&s, 1000);
    CHECK(hear(&s, "{\"t\": \"state\", \"seq\": 1, \"at\": 1000, \"spec\": \"0.24\", \"budget\": 4, \"used\": 1,"
                   " \"brake\": {\"at\": 14, \"below\": 13, \"after\": 2, \"on\": true, \"held\": 3},"
                   " \"machine\": {\"processors\": 16, \"busy\": 15, \"at\": 1000}, \"jobs\": ["
                   "{\"id\": \"J-1\", \"name\": \"t:a\", \"lanes\": 1, \"grants\": [{\"k\": 1, \"unit\": \"u\","
                   " \"rows\": [2], \"for\": 40}]}]}", 1000));
    session_want(&s, 900);
    CHECK(hear(&s, "{\"t\": \"events\", \"seq\": 2, \"at\": 1010, \"events\": [{\"e\": \"lanes\", \"at\": 1010,"
                   " \"brake\": {\"at\": 14, \"below\": 13, \"after\": 2, \"on\": false, \"held\": 0},"
                   " \"machine\": {\"processors\": 16, \"busy\": 12, \"at\": 1010}}]}", 1010));
    CHECK(near_to(past_series_mean(&s.past.held_back, 1000, 1010), 3));
    CHECK(near_to(past_series_mean(&s.past.held_back, 1010, 1020), 0));
    CHECK(near_to(past_series_mean(&s.past.busy, 990, 1000), 15) && near_to(past_series_mean(&s.past.busy, 1000, 1010), 12));
    CHECK(past_series_mean(&s.past.busy, 1011, 1020) < 0);

    plot_wants w = { s.state, &s.past, false, &time, 1020, 900, 460, 96, &THEME_LIGHT, count_letters, NULL, &s.colours };
    box plot = lanes_layout(&p, &w);
    CHECK(count_kind(&p, SHAPE_DOTS, soft) == 3);              /* rows 1, 3 and 4, from 1000 to 1010 */
    int x = plot.x + plot.w * (1005 - 960) / 60;
    lanes_tip(tip, sizeof tip, &w, plot, x, plot.y + 3);
    CHECK(strstr(tip, "Lane 1\nfree, and held back by the brake") != NULL);
    lanes_tip(tip, sizeof tip, &w, plot, plot.x + plot.w * (1015 - 960) / 60, plot.y + 3);
    CHECK(strstr(tip, "held back") == NULL);
    /* Where a right click asks what kept the machine busy: on what is dotted, and no other row. */
    double about;
    int right = plot.x + plot.w * (1015 - 960) / 60;
    CHECK(lanes_braked(&w, plot, x, plot.y + 3, &about) && near_to(about, 60.0 / plot.w));
    CHECK(!lanes_braked(&w, plot, x, plot.y + plot.h * 3 / 8, &about));     /* J-1's unit is there */
    CHECK(!lanes_braked(&w, plot, right, plot.y + 3, &about));

    plot = chart_layout(&p, &w);
    CHECK(chart_braked(&w, plot, plot.x + plot.w * (1005 - 960) / 60, &about));
    CHECK(!chart_braked(&w, plot, plot.x + plot.w * (1015 - 960) / 60, &about));
    /* With no frames: a piece may be as narrow as a column, and be all frame. */
    CHECK(count_kind(&p, SHAPE_GRID, soft) >= 1 && count_kind(&p, SHAPE_DOTS, soft) == 0);
    CHECK(count_kind(&p, SHAPE_FILL, soft) >= 2);              /* the load's line, at 15 and at 12 */
    x = plot.x + plot.w * (1005 - 960) / 60;
    chart_tip(tip, sizeof tip, &w, plot, x, plot.y + 5);
    CHECK(strstr(tip, "\n3    held back by the brake") != NULL && strstr(tip, "the machine: 12.0 processors busy") != NULL);
    chart_tip(tip, sizeof tip, &w, plot, plot.x + plot.w * (995 - 960) / 60, plot.y + 5);
    CHECK(strstr(tip, "held back") == NULL && strstr(tip, "the machine: 15.0 processors busy") != NULL);

    /* From an answer about the past, as from the events. */
    json *h = parse("{\"since\": 100, \"from\": 900, \"to\": 960, \"levels\": [[900, 4]],"
                    " \"brakes\": [[900, false, 0], [950, true, 2]], \"busy\": [[930, 14.5]], \"units\": []}");
    past_answer(&s.past, h);
    json_free(h);
    CHECK(near_to(past_series_mean(&s.past.held_back, 950, 960), 2) && near_to(past_series_mean(&s.past.held_back, 900, 950), 0));
    CHECK(near_to(past_series_mean(&s.past.busy, 920, 930), 14.5) && past_series_mean(&s.past.busy, 931, 940) < 0);
    /* Warden's samples are up to some 0.25 s more than 10 apart: one runs on from the one before
       (the review of 0.33.0, LK-5; the owner, 2026-12-30, "Join small gaps"), but not over a second. */
    h = parse("{\"since\": 100, \"from\": 900, \"to\": 960, \"levels\": [[900, 4]], \"brakes\": [],"
              " \"busy\": [[930, 14.5], [940.2, 13], [951.4, 12]], \"units\": []}");
    past_answer(&s.past, h);
    json_free(h);
    CHECK(near_to(past_series_mean(&s.past.busy, 929, 930), 14.5) && near_to(past_series_mean(&s.past.busy, 930.05, 930.15), 13));
    CHECK(past_series_mean(&s.past.busy, 940.3, 941.3) < 0 && near_to(past_series_mean(&s.past.busy, 941.5, 951), 12));
    /* Two closer than 10 s, as when the machine's clock is set back, among samples that are here
       already: the later begins where the earlier ends, and is not cut off there (LK-4). */
    h = parse("{\"since\": 100, \"from\": 900, \"to\": 960, \"levels\": [[900, 4]], \"brakes\": [],"
              " \"busy\": [[930, 14.5], [939.999, 13]], \"units\": []}");
    past_answer(&s.past, h);
    json_free(h);
    CHECK(near_to(past_series_mean(&s.past.busy, 921, 929), 14.5) && near_to(past_series_mean(&s.past.busy, 931, 939), 13));
    /* Nor is there a gap before a sample that was here first: the one at 1000, from 990 on. */
    for (int i = 0; i < 2; i++) {
        h = parse(i ? "{\"from\": 965, \"to\": 990, \"levels\": [[965, 4]], \"busy\": [[989.8, 13]], \"units\": []}"
                    : "{\"from\": 965, \"to\": 990, \"levels\": [[965, 4]], \"busy\": [[990, 13]], \"units\": []}");
        past_answer(&s.past, h);
        json_free(h);
        CHECK(near_to(past_series_mean(&s.past.busy, 981, 989.8), 13) && near_to(past_series_mean(&s.past.busy, 990, 1000), 15));
    }
    CHECK(near_to(past_series_mean(&s.past.busy, 989.85, 989.95), 15) && near_to(past_series_mean(&s.past.busy, 1000, 1010), 12));

    /* And in a day's answer, a step at a time. */
    day d = { 0 };
    d.asked_from = 0;
    d.asked_to = 30;
    d.asked_step = 10;
    h = parse("{\"from\": 0, \"to\": 30, \"step\": 10, \"steps\": 3, \"budget\": [4, 4, null],"
              " \"held\": [0, 2.5, null], \"busy\": [9.5, null, null], \"jobs\": [], \"services\": []}");
    day_answer(&d, h);
    json_free(h);
    CHECK(d.held[0] == 0 && d.held[1] == 2.5 && d.held[2] < 0 && d.busy[0] == 9.5 && d.busy[1] < 0);
    day_free(&d);
    past_free(&s.past);
    session_lost(&s);
    picture_free(&p);
}

/* A unit that has run far past its longest run on record (the owner, 2026-12-29): three hung for 40
   minutes, and the job was said to end about now. */
static void test_a_unit_that_may_hang(void)
{
    session s;
    picture p = { 0 };
    stretch time = { .span = 60 };
    char text[256];
    session_begin(&s, catch_sent, NULL);
    session_opened(&s, 1000);
    CHECK(hear(&s, "{\"t\": \"state\", \"seq\": 1, \"at\": 1000, \"spec\": \"0.24\", \"budget\": 4, \"used\": 3, \"jobs\": ["
                   "{\"id\": \"J-1\", \"name\": \"t:a\", \"lanes\": 3, \"grants\": ["
                   "{\"k\": 1, \"unit\": \"u\", \"rows\": [1], \"for\": 60}, {\"k\": 2, \"unit\": \"new\", \"rows\": [2], \"for\": 9000},"
                   " {\"k\": 3, \"unit\": \"v\", \"rows\": [3], \"for\": 100}],"
                   " \"units\": {\"offered\": [], \"held\": [], \"times\": {\"u\": [9, 10], \"new\": [5, null], \"v\": [90, 100]}},"
                   " \"expected\": {\"at\": 1000, \"left\": 0, \"unknown\": 0}}]}", 1000));
    const json *job = json_get_array(s.state, "jobs")->item[0];
    CHECK(!state_trouble(s.state, job, 1009, text, sizeof text));       /* 69 s: not a minute past it */
    job_ends(text, sizeof text, s.state, job, 1009);
    CHECK(strcmp(text, "about now") == 0);
    CHECK(state_trouble(s.state, job, 1010, text, sizeof text));
    CHECK(strcmp(text, "u may hang: 70 s, and its longest run took 10 s") == 0);
    job_ends(text, sizeof text, s.state, job, 1010);
    CHECK(strcmp(text, "overdue") == 0);
    CHECK(state_trouble(s.state, job, 1200, text, sizeof text) && strstr(text, "\nand so may 1 more"));
    session_want(&s, 900);
    plot_wants w = { s.state, &s.past, false, &time, 1010, 900, 460, 96, &THEME_LIGHT, count_letters, NULL, &s.colours };
    chart_layout(&p, &w);
    CHECK(text_shape(&p, "! J-1  t:a") != NULL && text_shape(&p, "overdue") != NULL);
    lanes_layout(&p, &w);
    CHECK(text_shape(&p, "0 waiting, 0 done, overdue") != NULL);
    past_free(&s.past);
    session_lost(&s);
    picture_free(&p);
}

/* What kept the machine busy (the owner, 2026-12-29): asked about a moment, the nearest snapshot
   of the answer in lines; and why there is none. */
static void test_what_kept_the_machine_busy(void)
{
    session s;
    causes_line line[CAUSES_LINES];
    session_begin(&s, catch_sent, NULL);
    session_opened(&s, 5000);
    CHECK(!session_ask_causes(&s, 4990, 0, 5000));              /* no state yet */
    CHECK(hear(&s, "{\"t\": \"state\", \"seq\": 1, \"at\": 5000, \"spec\": \"0.24\", \"budget\": 4, \"used\": 0,"
                   " \"store\": {\"path\": \"h\"}, \"jobs\": []}", 5000));
    CHECK(session_ask_causes(&s, 4990, 0, 5000) && s.causes.waiting);
    /* Another question before the answer: the first one's is not taken. */
    CHECK(session_ask_causes(&s, 4980, 60, 5000));
    CHECK(near_to(s.causes.about, 60));
    CHECK(session_ask_causes(&s, 4990, 2, 5000));
    CHECK(near_to(s.causes.about, CAUSES_ABOUT));
    CHECK(!hear(&s, "{\"t\": \"history\", \"key\": \"why2\", \"what\": \"causes\", \"causes\": []}", 5000) && s.causes.waiting);
    CHECK(!hear(&s, "{\"t\": \"history\", \"key\": \"why3\", \"what\": \"causes\", \"causes\": ["
                    "{\"at\": 4980, \"processors\": 16, \"busy\": 15.5, \"processes\": []},"
                    "{\"at\": 4991, \"processors\": 16, \"busy\": 14.9, \"others\": 0.4, \"unseen\": 2.1, \"processes\": ["
                    "{\"name\": \"python.exe\", \"n\": 1, \"busy\": 7.54, \"session\": \"stride-10\"},"
                    "{\"name\": \"node.exe\", \"n\": 3, \"busy\": 4, \"job\": \"J-5\", \"job_name\": \"web:test\", \"session\": \"R&D\"},"
                    "{\"name\": \"b.exe\", \"n\": 1, \"busy\": 0.8, \"service\": \"tbbroker\"},"
                    "{\"name\": \"c.exe\", \"n\": 1, \"busy\": 0.5},"
                    "{\"name\": \"System\", \"n\": 1, \"busy\": 0.4},"
                    "{\"name\": \"bash.exe\", \"n\": 1, \"busy\": 0.1, \"session\": \"stride-10\"}]}]}", 5000));
    CHECK(!s.causes.waiting && s.causes.answer);
    CHECK(causes_say(&s.causes, 5000, line) == 8);
    CHECK(strncmp(line[0].what, "14.9 of 16 processors busy at ", 30) == 0 && !line[0].much[0]);
    CHECK(strcmp(line[1].what, "python.exe  Claude session stride-10") == 0 && strcmp(line[1].much, "7.5") == 0);
    CHECK(strcmp(line[2].what, "node.exe x3  J-5 web:test  Claude session R&D") == 0 && strcmp(line[2].much, "4.0") == 0);
    CHECK(strcmp(line[3].what, "b.exe  service tbbroker") == 0);
    /* What used less than half a processor is among the others, unless a session started it. */
    CHECK(strcmp(line[4].what, "c.exe") == 0);
    CHECK(strcmp(line[5].what, "bash.exe  Claude session stride-10") == 0 && strcmp(line[5].much, "0.1") == 0);
    CHECK(strcmp(line[6].what, "other processes") == 0 && strcmp(line[6].much, "0.8") == 0);
    CHECK(strcmp(line[7].what, "processes that had ended, and interrupts") == 0);
    /* A Warden after 0.35.0 says the interrupts by themselves. */
    CHECK(session_ask_causes(&s, 4990, 0, 5000));
    CHECK(!hear(&s, "{\"t\": \"history\", \"key\": \"why4\", \"what\": \"causes\", \"causes\": ["
                    "{\"at\": 4991, \"processors\": 16, \"busy\": 14.9, \"interrupts\": 0.4, \"unseen\": 0.3, \"processes\": []}]}", 5000));
    CHECK(causes_say(&s.causes, 5000, line) == 3);
    CHECK(strcmp(line[1].what, "interrupts") == 0 && strcmp(line[1].much, "0.4") == 0);
    CHECK(strcmp(line[2].what, "processes too short to be seen") == 0 && strcmp(line[2].much, "0.3") == 0);
    /* None near enough; a Warden from before it; and a connection that went. */
    CHECK(session_ask_causes(&s, 4900, 0, 5000));
    CHECK(!hear(&s, "{\"t\": \"history\", \"key\": \"why5\", \"what\": \"causes\", \"causes\": [{\"at\": 4920}]}", 5000));
    CHECK(causes_say(&s.causes, 5000, line) == 1 && strstr(line[0].what, "has no snapshot"));
    CHECK(session_ask_causes(&s, 4990, 0, 5000));
    hear(&s, "{\"t\": \"no\", \"key\": \"why6\", \"why\": \"`what` is `units` or `lanes`\"}", 5000);
    CHECK(!s.causes.waiting && causes_say(&s.causes, 5000, line) == 1 && strstr(line[0].what, "did not say"));
    CHECK(session_ask_causes(&s, 4990, 0, 5000));
    session_lost(&s);
    CHECK(!s.causes.waiting && !s.causes.answer);
}

static void test_the_larger_views(const char *folder)
{
    session s;
    picture p = { 0 };
    stretch time = { .span = 60 };
    char tip[512];
    session_begin(&s, catch_sent, NULL);
    session_opened(&s, 1000);
    plot_wants w = { NULL, &s.past, false, &time, 1002, 900, 460, 96, &THEME_LIGHT, count_letters, NULL };
    CHECK(chart_layout(&p, &w).w == 0 && text_shape(&p, "No Warden is listening"));
    CHECK(lanes_layout(&p, &w).w == 0 && text_shape(&p, "No Warden is listening"));

    session_want(&s, 940);
    hear_recorded(&s, folder, 3);
    session_want(&s, 940);
    w.state = s.state;
    /* J-1 on two lanes and a service on one; from 1001.6 on J-2 on one lane, and soon on two. */
    box plot = chart_layout(&p, &w);
    unsigned one = THEME_LIGHT.series[0];
    int x = plot.x + (int)(plot.w * (1001.2 - 942) / 60);
    CHECK(near_to(past_held(&s.past, 0, 1001, 1002), 2) && near_to(past_held(&s.past, 0, 995, 1000), 5));
    CHECK(abs(column_of(&p, x, one) - 2 * (int)(plot.h / (5 * 1.06))) <= 2);
    CHECK(text_shape(&p, "5 of 4 lanes") && text_shape(&p, "J-1  toy:all") && text_shape(&p, "4 / 3"));
    CHECK(text_shape(&p, "about 28 s") && text_shape(&p, "now") && text_shape(&p, "-10 s"));
    chart_tip(tip, sizeof tip, &w, plot, x, plot.y + 5);
    CHECK(strstr(tip, "3 lanes in use\n2    J-1  toy:all\n1    services") != NULL);

    plot = lanes_layout(&p, &w);
    CHECK(text_shape(&p, "5") && text_shape(&p, "J-1 t/b"));        /* a fifth row, above the budget */
    CHECK(text_shape(&p, "t/f") && text_shape(&p, "3 waiting, 4 done, ends in about 28 s"));
    lanes_tip(tip, sizeof tip, &w, plot, x, plot.y + 3);
    CHECK(strstr(tip, "Lane 1\nJ-1  toy:all\nt/b\nrunning for 12 s of about 20 s, from ") != NULL);
    lanes_tip(tip, sizeof tip, &w, plot, plot.x + plot.w - 1, plot.y + plot.h - 3);
    CHECK(strstr(tip, "Lane 5") && strstr(tip, "a lane more for build"));
    lanes_tip(tip, sizeof tip, &w, plot, plot.x + 3, plot.y + 3);
    CHECK(!tip[0]);

    /* In the window the top line is in the titlebar, in its colours, between the icon and the
       buttons, and the rest is as far below it as below the line of its own. */
    box below = chart_layout(&p, &w);
    theme caption = THEME_LIGHT;
    caption.surface = 0x0078D7;
    caption.ink = caption.soft = 0xFFFFFF;
    plot_wants titled = w;
    titled.head = (box){ 32, 0, 752, 32 };
    titled.caption = &caption;
    plot = chart_layout(&p, &titled);
    CHECK(p.shape[1].kind == SHAPE_FILL && p.shape[1].colour == 0x0078D7 && is_box(&p.shape[1], 0, 0, 900, 32));
    const shape *lanes = text_shape(&p, "5 of 4 lanes");
    CHECK(lanes && lanes->at.x == 32 && lanes->at.y == 0 && lanes->at.h == 32 && lanes->colour == 0xFFFFFF);
    CHECK(plot.y == 38 && below.y == 34 && plot.h == below.h - 4);
    CHECK(text_shape(&p, "J-1  toy:all") && text_shape(&p, "J-1  toy:all")->colour == THEME_LIGHT.ink);
    for (size_t i = 0; i < p.count; i++)
        CHECK(p.shape[i].kind != SHAPE_TEXT || !p.shape[i].text[0] || p.shape[i].at.y >= 38
              || p.shape[i].at.x + p.shape[i].at.w <= 32 + 752);
    titled.state = NULL;
    CHECK(lanes_layout(&p, &titled).w == 0);
    const shape *none = text_shape(&p, "No Warden is listening");
    CHECK(none && none->at.y == 32 && none->at.y + none->at.h == 460 - 8);

    /* Warden's refusal of the past is the end of asking; a new state begins it again. */
    sends = 0;
    char no[64];
    snprintf(no, sizeof no, "{\"t\": \"no\", \"key\": \"units%d\", \"why\": \"x\"}", s.past.asked);
    CHECK(s.past.waiting);
    hear(&s, no, 1002);
    session_want(&s, 900);
    CHECK(!s.past.waiting && sends == 0);
    past_free(&s.past);
    session_lost(&s);
    picture_free(&p);
}

/* Warden sends a monitor that fell behind a whole new state. What was known stays, and only
   what was missed is asked for. */
static void test_a_state_in_the_middle(void)
{
    session s;
    session_begin(&s, catch_sent, NULL);
    session_opened(&s, 1000);
    CHECK(hear(&s, "{\"t\": \"state\", \"seq\": 1, \"at\": 1000, \"spec\": \"0.14\", \"jobs\": [{\"id\": \"J-1\", \"name\": \"t:x\","
                   " \"grants\": [{\"k\": 1, \"unit\": \"a\", \"rows\": [1], \"for\": 10}, {\"k\": 2, \"unit\": \"b\", \"rows\": [2], \"for\": 5}]}]}", 1000));
    session_want(&s, 900);
    CHECK(hear(&s, "{\"t\": \"history\", \"key\": \"units1\", \"since\": 100, \"units\": [{\"job\": \"J-1\", \"name\": \"t:x\", \"k\": 0,"
                   " \"unit\": \"old\", \"rows\": [1], \"from\": 950, \"to\": 960}]}", 1000));
    CHECK(hear(&s, "{\"t\": \"events\", \"seq\": 2, \"at\": 1003, \"events\": [{\"e\": \"lanes\", \"used\": 2, \"at\": 1003}]}", 1003));
    CHECK(s.past.count == 3 && s.past.whole == 900);
    /* From 1003 to 1009 nothing is heard: `a` ended, `c` came and went, and `d` runs. */
    sends = 0;
    CHECK(hear(&s, "{\"t\": \"state\", \"seq\": 9, \"at\": 1009, \"spec\": \"0.14\", \"jobs\": [{\"id\": \"J-1\", \"name\": \"t:x\","
                   " \"grants\": [{\"k\": 2, \"unit\": \"b\", \"rows\": [2], \"for\": 14}, {\"k\": 4, \"unit\": \"d\", \"rows\": [1], \"for\": 1}]}]}", 1009));
    CHECK(s.past.count == 4 && s.past.whole == 900);                /* all of it is still here */
    CHECK(near_to(past_held(&s.past, 0, 940, 970), 10));
    CHECK(s.past.item[0].to == 1009 && s.past.item[0].guessed);     /* for want of a better one */
    session_want(&s, 900);
    CHECK(sends == 2 && last_sent("\"units2\"") && last_sent("\"from\": 1003, \"to\": 1009.000}"));
    CHECK(hear(&s, "{\"t\": \"history\", \"key\": \"units2\", \"since\": 100, \"units\": ["
                   "{\"job\": \"J-1\", \"k\": 1, \"unit\": \"a\", \"rows\": [1], \"from\": 990, \"to\": 1004, \"result\": \"fail\"},"
                   "{\"job\": \"J-1\", \"k\": 3, \"unit\": \"c\", \"rows\": [1], \"from\": 1004, \"to\": 1008},"
                   "{\"job\": \"J-1\", \"k\": 2, \"unit\": \"b\", \"rows\": [2], \"from\": 995, \"to\": null},"
                   "{\"job\": \"J-1\", \"k\": 4, \"unit\": \"d\", \"rows\": [1], \"from\": 1008, \"to\": null}]}", 1009));
    CHECK(s.past.count == 5 && s.past.whole == 900 && s.past.hole == 0);
    CHECK(s.past.item[0].to == 1004 && s.past.item[0].failed && !s.past.item[0].guessed);
    CHECK(near_to(past_held(&s.past, 0, 1000, 1009), 9 + 4 + 4 + 1));
    session_want(&s, 900);
    CHECK(sends == 2);                                              /* nothing is missing now */

    /* Two more, the second while the first one's hole is asked for: that of the second is next. */
    const char *again = "{\"t\": \"state\", \"seq\": %d, \"at\": %d, \"spec\": \"0.14\", \"jobs\": []}";
    char m[200];
    snprintf(m, sizeof m, again, 20, 1020);
    CHECK(hear(&s, m, 1020));
    session_want(&s, 900);
    CHECK(last_sent("\"units3\"") && last_sent("\"from\": 1009, \"to\": 1020.000}"));
    snprintf(m, sizeof m, again, 30, 1030);
    CHECK(hear(&s, m, 1030));
    CHECK(hear(&s, "{\"t\": \"history\", \"key\": \"units3\", \"since\": 100, \"units\": []}", 1030));
    session_want(&s, 900);
    CHECK(last_sent("\"units4\"") && last_sent("\"from\": 1020, \"to\": 1030.000}"));
    CHECK(hear(&s, "{\"t\": \"no\", \"key\": \"units4\", \"why\": \"x\"}", 1030));
    session_want(&s, 900);
    CHECK(s.past.hole == 0 && s.past.since == 100 && last_sent("\"used\"") == false && last_sent("\"units4\""));
    /* A refusal of the stretch before the record is not taken for "there is nothing before"
       (LO-3): it is asked for again after a while. */
    s.past.whole = 950;
    session_want(&s, 900);
    CHECK(last_sent("\"units5\""));
    CHECK(hear(&s, "{\"t\": \"no\", \"key\": \"units5\", \"why\": \"16 answers are not yet sent\"}", 1030));
    CHECK(s.past.since == 100);
    session_want(&s, 900);
    CHECK(last_sent("\"units5\""));                   /* not at once */
    session_tick(&s, 1030 + SESSION_RETRY);
    session_want(&s, 900);
    CHECK(last_sent("\"units6\""));
    /* Another Warden: nothing of this one's stays. */
    session_lost(&s);
    CHECK(s.past.count == 0 && s.past.whole == 0);

    /* A service's lanes that ended while nothing was heard are guessed, as a unit's are, so that
       the answer about the hole sets their end (LO-9). */
    session_opened(&s, 2000);
    CHECK(hear(&s, "{\"t\": \"state\", \"seq\": 1, \"at\": 2000, \"spec\": \"0.14\", \"jobs\": [],"
                   " \"services\": [{\"key\": \"svc-1\", \"name\": \"svc\", \"rows\": [3]}]}", 2000));
    session_want(&s, 1900);
    CHECK(hear(&s, "{\"t\": \"events\", \"seq\": 2, \"at\": 2003, \"events\": [{\"e\": \"lanes\", \"used\": 1, \"at\": 2003}]}", 2003));
    CHECK(hear(&s, "{\"t\": \"state\", \"seq\": 9, \"at\": 2009, \"spec\": \"0.14\", \"jobs\": [], \"services\": []}", 2009));
    const held *svc = NULL;
    for (size_t i = 0; i < s.past.count; i++)
        if (s.past.item[i].kind == HELD_SERVICE)
            svc = &s.past.item[i];
    CHECK(svc && svc->to == 2009 && svc->guessed);
    session_lost(&s);
    past_free(&s.past);
}

/* A view that draws the past opened long after the watch began, with the strip, which keeps none,
   until then: the past is whole up to the last batch, not to the state the watch began with, and
   what came between is asked for. */
static void test_a_view_opened_later(void)
{
    session s;
    session_begin(&s, catch_sent, NULL);
    session_opened(&s, 1000);
    CHECK(hear(&s, "{\"t\": \"state\", \"seq\": 1, \"at\": 1000, \"spec\": \"0.14\", \"jobs\": [{\"id\": \"J-1\", \"name\": \"t:x\","
                   " \"grants\": [{\"k\": 1, \"unit\": \"a\", \"rows\": [1], \"for\": 10}]}]}", 1000));
    CHECK(hear(&s, "{\"t\": \"events\", \"seq\": 2, \"at\": 1040, \"events\": [{\"e\": \"done\", \"job\": \"J-1\", \"k\": 1,"
                   " \"result\": \"pass\", \"at\": 1030}, {\"e\": \"go\", \"job\": \"J-1\", \"k\": 2, \"unit\": \"b\", \"rows\": [2], \"at\": 1040}]}", 1040));
    CHECK(hear(&s, "{\"t\": \"events\", \"seq\": 3, \"at\": 1100, \"events\": [{\"e\": \"lanes\", \"used\": 1, \"at\": 1100}]}", 1100));
    sends = 0;
    session_want(&s, 900);
    CHECK(sends == 1 && last_sent("\"from\": 900, \"to\": 1100.000"));
    CHECK(s.past.count == 1 && s.past.item[0].k == 2 && near_to(s.past.item[0].from, 1040));
    CHECK(s.past.seen == 1100);
    session_lost(&s);
    past_free(&s.past);
}

/* Far back: a stretch from the history on disk, which does not reach to now. */
static void test_the_far_past(void)
{
    const double now = 100000000, day = 86400;
    session s;
    char m[1024], tip[512];
    session_begin(&s, catch_sent, NULL);
    session_opened(&s, now);
    CHECK(near_to(session_since(&s, now), now - PAST_KEPT));
    snprintf(m, sizeof m, "{\"t\": \"state\", \"seq\": 1, \"at\": %.0f, \"spec\": \"0.15\", \"budget\": 4, \"used\": 1,"
             " \"store\": {\"path\": \"x\", \"days\": 30, \"why\": null}, \"jobs\": [{\"id\": \"J-2\", \"name\": \"toy:now\","
             " \"grants\": [{\"k\": 1, \"unit\": \"u\", \"rows\": [1], \"for\": 5}]}]}", now);
    CHECK(hear(&s, m, now));

    /* A view at now draws from the stretch that reaches to now, and asks for earlier Wardens too. */
    sends = 0;
    CHECK(session_view(&s, now - 600, now, now) == &s.past && sends == 1);
    CHECK(last_sent("\"units1\"") && last_sent("\"from\": 99999250,") && last_sent("\"earlier\": true"));
    /* An earlier Warden's J-2 is another job than this one's, and has another colour. */
    snprintf(m, sizeof m, "{\"t\": \"history\", \"key\": \"units1\", \"since\": %.0f, \"units\": ["
             "{\"job\": \"J-2\", \"name\": \"toy:then\", \"warden\": 7, \"k\": 1, \"unit\": \"v\", \"w\": 2, \"rows\": [1, 2],"
             " \"from\": %.0f, \"to\": %.0f, \"end\": \"lost\"},"
             "{\"job\": \"J-2\", \"name\": \"toy:now\", \"k\": 1, \"unit\": \"u\", \"w\": 1, \"rows\": [1], \"from\": %.0f, \"to\": null}]}",
             now - 20 * day, now - 300, now - 200, now - 5);
    CHECK(hear(&s, m, now));
    CHECK(s.past.jobs == 2 && s.past.count == 2 && near_to(session_since(&s, now), now - 20 * day));
    stretch time = { .span = 600 };
    plot_wants w = { s.state, &s.past, false, &time, now, 900, 460, 96, &THEME_LIGHT, count_letters, NULL, &s.colours };
    CHECK(past_colour(&w, 0) != past_colour(&w, 1));
    picture p = { 0 };
    box plot = lanes_layout(&p, &w);
    lanes_tip(tip, sizeof tip, &w, plot, plot.x + plot.w * 350 / 600, plot.y + 3);
    CHECK(strstr(tip, "J-2  toy:then\nv\ncut off when its Warden ended\n") != NULL);

    /* Three days back: a stretch of its own is asked for, with a quarter of a view more on each side. */
    double to = now - 3 * day, from = to - 600;
    sends = 0;
    const past *back = session_view(&s, from, to, now);
    CHECK(back == &s.back && back->count == 0 && s.coming.waiting);
    CHECK(sends == 1 && last_sent("\"far1\"") && last_sent("\"from\": 99740050, \"to\": 99740950.000, \"earlier\": true"));
    CHECK(session_view(&s, from - 5000, to - 5000, now) == back && sends == 1);     /* one question at a time */
    /* It is shown when it has come whole. */
    snprintf(m, sizeof m, "{\"t\": \"history\", \"key\": \"far1\", \"since\": %.0f, \"more\": true, \"units\": [{\"job\": \"J-9\","
             " \"name\": \"toy:a\", \"warden\": 3, \"k\": 1, \"unit\": \"a\", \"rows\": [1], \"from\": %.0f, \"to\": %.0f}]}",
             now - 20 * day, from + 10, from + 20);
    CHECK(hear(&s, m, now) && s.back.count == 0);
    snprintf(m, sizeof m, "{\"t\": \"history\", \"key\": \"far1\", \"since\": %.0f, \"units\": [{\"job\": \"J-1\","
             " \"name\": \"toy:b\", \"warden\": 4, \"k\": 1, \"unit\": \"b\", \"rows\": [1], \"from\": %.0f, \"to\": %.0f}]}",
             now - 20 * day, from + 30, from + 40);
    CHECK(hear(&s, m, now) && s.back.count == 2 && s.back.jobs == 2 && !s.coming.waiting && s.coming.count == 0);
    sends = 0;
    CHECK(session_view(&s, from, to, now) == back && sends == 0);
    CHECK(session_view(&s, from - 100, to - 100, now) == back && sends == 0);       /* within what is here */
    time = (stretch){ .span = 600, .to = to, .still = true };
    w.past = back;
    plot = chart_layout(&p, &w);
    chart_tip(tip, sizeof tip, &w, plot, plot.x + plot.w * 15 / 600, plot.y + 5);
    CHECK(strstr(tip, "1 lane in use\n1    J-9  toy:a") != NULL);
    CHECK(strlen(tip) > strlen("12:34:56    1 lane in use\n1    J-9  toy:a"));     /* the day stands before the time */

    /* What Warden refuses is said, and not asked for again in the same view at once. */
    CHECK(session_view(&s, from - 5000, to - 5000, now) == back && sends == 1 && last_sent("\"far2\""));
    CHECK(hear(&s, "{\"t\": \"no\", \"key\": \"far2\", \"why\": \"too many\"}", now));
    CHECK(session_view(&s, from - 5000, to - 5000, now) == back && sends == 1 && back->count == 0);
    session_tick(&s, now + 1);
    CHECK(session_view(&s, from - 5000, to - 5000, now + 1) == back && sends == 1);
    time.to = to - 5000;
    chart_layout(&p, &w);
    CHECK(text_shape(&p, "too many") != NULL);
    w.asking = true;
    chart_layout(&p, &w);
    CHECK(text_shape(&p, "asking Warden for this time") != NULL);
    w.asking = false;
    /* A shorter view inside it is asked for, as the refusal said to do; and after a while the
       same one again. It was held as had for the rest of the connection (LO-3). */
    CHECK(session_view(&s, from - 5000, from - 4800, now + 1) == back && sends == 2 && last_sent("\"far3\""));
    CHECK(hear(&s, "{\"t\": \"no\", \"key\": \"far3\", \"why\": \"too many\"}", now + 1));
    CHECK(session_view(&s, from - 5000, from - 4800, now + 2) == back && sends == 2);
    CHECK(session_view(&s, from - 5000, from - 4800, now + 1 + SESSION_RETRY) == back && sends == 3
          && last_sent("\"far4\""));
    /* One that is not answered at all is let go, and asked again. */
    session_tick(&s, now + 1 + SESSION_RETRY);
    CHECK(s.coming.waiting);
    session_tick(&s, now + 1 + SESSION_RETRY + SESSION_ANSWER);
    CHECK(!s.coming.waiting);
    CHECK(session_view(&s, from - 5000, from - 4800, now + 1 + SESSION_RETRY + SESSION_ANSWER) == back
          && last_sent("\"far5\""));     /* pings came between */

    /* A Warden with no history on disk is asked for no more than its two hours. */
    session_opened(&s, now);
    snprintf(m, sizeof m, "{\"t\": \"state\", \"seq\": 1, \"at\": %.0f, \"spec\": \"0.14\", \"store\": null}", now);
    CHECK(hear(&s, m, now));
    CHECK(session_view(&s, from, to, now) == &s.past && !last_sent("earlier") && last_sent("\"from\": 99992800,"));
    session_lost(&s);
    past_free(&s.past);
    past_free(&s.back);
    past_free(&s.coming);
    picture_free(&p);
}

static const shape *fill_at(const picture *p, box plot, int x, unsigned colour)
{
    for (size_t i = 0; i < p->count; i++) {
        const shape *s = &p->shape[i];
        if (s->kind == SHAPE_FILL && s->colour == colour && x >= s->at.x && x < s->at.x + s->at.w
            && s->at.y >= plot.y && s->at.y < plot.y + plot.h && s->at.h > 1)
            return s;
    }
    return NULL;
}

/* A whole day, by project. */
static void test_a_day(void)
{
    const double now = 1e8, hour = 3600;
    session s;
    char m[1024], tip[1024];
    session_begin(&s, catch_sent, NULL);
    session_opened(&s, now);
    snprintf(m, sizeof m, "{\"t\": \"state\", \"seq\": 1, \"at\": %.0f, \"spec\": \"0.17\", \"budget\": 12, \"used\": 0,"
             " \"jobs\": [], \"services\": [], \"store\": {\"path\": \"x\", \"days\": 30}}", now);
    CHECK(hear(&s, m, now));
    /* The strip's ten minutes are asked for from Warden's memory alone: a Warden that starts
       fills it from its store (the owner, 2026-12-13). */
    CHECK(last_sent("\"key\": \"used\"") && !last_sent("earlier"));
    sends = 0;
    /* Asked for with a quarter more before it, in steps of whole numbers of 87 seconds. */
    const day *d = session_day(&s, now - DAY_MOST, now, now);
    CHECK(d == &s.day && d->waiting && sends == 1 && !d->steps);
    CHECK(last_sent("\"day1\"") && last_sent("\"what\": \"lanes\"") && last_sent("\"step\": 87") && last_sent("\"earlier\": true"));
    CHECK(near_to(fmod(d->asked_from, 87), 0) && d->asked_from <= now - 1.25 * DAY_MOST && near_to(d->asked_to, now));
    session_day(&s, now - DAY_MOST, now, now);
    CHECK(sends == 1);          /* one question at a time */

    /* An answer in steps of two hours from 24 hours ago: two jobs of one project and one of another,
       a service; the first four hours with no Warden, and a budget that changes. */
    snprintf(m, sizeof m, "{\"t\": \"history\", \"key\": \"day1\", \"what\": \"lanes\", \"from\": %.0f, \"to\": %.0f,"
             " \"since\": %.0f, \"step\": 7200, \"steps\": 12, \"budget\": [null, null, 12, 12, 12, 12, 12, 12, 12, 12, 10, 10],"
             " \"jobs\": [{\"job\": \"J-1\", \"name\": \"toy:all\", \"warden\": 3, \"first\": 2, \"lanes\": [6, 6]},"
             " {\"job\": \"J-1\", \"name\": \"toy:all\", \"first\": 3, \"lanes\": [2]},"
             " {\"job\": \"J-2\", \"name\": \"desk:ui\", \"first\": 3, \"lanes\": [1.5, 0, 3]}],"
             " \"services\": [{\"key\": \"k\", \"name\": \"cache\", \"first\": 11, \"lanes\": [4]}]}",
             now - 24 * hour, now, now - 20 * hour);
    CHECK(hear(&s, m, now) && !d->waiting && d->steps == 12 && d->count == 4 && d->projects == 2);
    CHECK(strcmp(d->project[0], "toy") == 0 && strcmp(d->project[1], "desk") == 0 && d->budget[0] < 0 && d->budget[11] == 10);
    stretch time = { .span = DAY_MOST };
    plot_wants w = { s.state, &s.past, false, &time, now, 1000, 520, 96, &THEME_LIGHT, count_letters, NULL, &s.colours, d };
    picture p = { 0 };
    box plot = chart_layout(&p, &w);
    CHECK(plot_long(&w) && plot.w > 400 && plot.h > 100);
    for (size_t i = 0; i < p.count; i++) {
        const box *b = &p.shape[i].at;
        CHECK(b->w >= 0 && b->h >= 0 && b->x >= 0 && b->y >= 0 && b->x + b->w <= w.width && b->y + b->h <= w.height);
    }
    /* Seven hours in, toy has eight lanes and desk one and a half on top of them. */
    double a_lane = plot.h / (12 * 1.06);
    int x = plot.x + plot.w * 7 / 24;
    const shape *toy = fill_at(&p, plot, x, THEME_LIGHT.series[0]), *desk = fill_at(&p, plot, x, THEME_LIGHT.series[1]);
    CHECK(toy && abs(toy->at.h - (int)(8 * a_lane)) <= 2 && toy->at.y + toy->at.h == plot.y + plot.h);
    CHECK(desk && abs(desk->at.h - (int)(1.5 * a_lane)) <= 3 && desk->at.y < toy->at.y);
    CHECK(!fill_at(&p, plot, plot.x + plot.w * 3 / 24, THEME_LIGHT.series[0]));
    CHECK(fill_at(&p, plot, plot.x + plot.w - 3, THEME_LIGHT.plain) != NULL);
    /* toy 28 lane-hours, desk 9, the service 8; 20 hours of lanes, 232 in all. */
    CHECK(text_shape(&p, "toy") && text_shape(&p, "28.0") && text_shape(&p, "9.0") && text_shape(&p, "8.0"));
    CHECK(text_shape(&p, "45.0") && text_shape(&p, "19 %") && text_shape(&p, "all") && text_shape(&p, "before Warden's record"));
    CHECK(!text_shape(&p, "now") && !text_shape(&p, "here for"));
    /* The scale says the last budget on screen, the day's own, and not the state's. */
    const shape *ten = text_shape(&p, "10");
    CHECK(ten && ten->at.x < plot.x && abs(ten->at.y + ten->at.h / 2 - (plot.y + plot.h - (int)(10 * a_lane + 0.5))) <= 1);
    chart_tip(tip, sizeof tip, &w, plot, x, plot.y + 5);
    CHECK(strstr(tip, "9.5 lanes in use\n8.0    toy:  all\n1.5    desk:  ui") != NULL);
    chart_tip(tip, sizeof tip, &w, plot, plot.x + plot.w / 24, plot.y + 5);
    CHECK(strstr(tip, "no Warden ran") != NULL);

    /* Back in time the line above names both days. */
    char day_then[32], line_then[160] = "";
    time_t end = (time_t)(now - 2 * DAY_MOST);
    strftime(day_then, sizeof day_then, " to %a %d %b ", localtime(&end));
    time = (stretch){ .span = DAY_MOST, .to = now - 2 * DAY_MOST, .still = true };
    chart_layout(&p, &w);
    for (size_t i = 0; i < p.count; i++)
        if (strstr(p.shape[i].text, "not now"))
            snprintf(line_then, sizeof line_then, "%s", p.shape[i].text);
    CHECK(strstr(line_then, day_then) != NULL);
    time = (stretch){ .span = DAY_MOST };

    /* With little height some projects are left out, and the last line still is all of them. */
    w.height = PLOT_LEAST_HEIGHT;
    chart_layout(&p, &w);
    CHECK(text_shape(&p, "all") && text_shape(&p, "45.0"));

    /* At now it is asked for again once there is a step more; back in time, when the view leaves what is here. */
    session_day(&s, now + 80 - DAY_MOST, now + 80, now + 80);
    CHECK(sends == 1);
    session_day(&s, now + 90 - DAY_MOST, now + 90, now + 90);
    CHECK(sends == 2 && d->waiting && d->steps == 12);          /* the old one is shown meanwhile */
    snprintf(m, sizeof m, "{\"t\": \"no\", \"key\": \"day%d\", \"why\": \"a reason\"}", d->asked);
    CHECK(hear(&s, m, now + 90) && !d->waiting && text_shape(&p, "a reason") == NULL);
    chart_layout(&p, &w);
    CHECK(text_shape(&p, "a reason") != NULL);
    session_day(&s, now + 91 - DAY_MOST, now + 91, now + 91);
    CHECK(sends == 2);
    session_day(&s, now - 3 * DAY_MOST, now - 2 * DAY_MOST, now + 91);
    CHECK(sends == 3 && d->asked_to < now - DAY_MOST);

    /* Another connection: the figures go, and a project keeps its colour. */
    session_lost(&s);
    CHECK(!d->steps && !d->waiting && d->projects == 2);
    day_free(&s.day);
    past_free(&s.past);
    picture_free(&p);
}

/* A line of ink one pixel high, at `y`, over the column `x`. */
static const shape *ink_line(const picture *p, int x, int y)
{
    for (size_t i = 0; i < p->count; i++) {
        const shape *s = &p->shape[i];
        if (s->kind == SHAPE_FILL && s->colour == THEME_LIGHT.ink && s->at.h == 1 && s->at.y == y
            && x >= s->at.x && x < s->at.x + s->at.w)
            return s;
    }
    return NULL;
}

/* A Warden that says the levels of its budget, and the rows of its jobs (spec/monitor.md section
   8a): 12 lanes from 9400, 18 from 9700. A job of 9500 to 9900, J-3, has gone; J-5 waits now. */
static void hear_levels(session *s, bool levels)
{
    session_begin(s, catch_sent, NULL);
    session_opened(s, 10000);
    CHECK(hear(s, "{\"t\": \"state\", \"seq\": 1, \"at\": 10000, \"spec\": \"0.17\", \"budget\": 12, \"used\": 0, \"jobs\": ["
                  "{\"id\": \"J-5\", \"name\": \"t:now\", \"lanes\": 0, \"units\": {\"offered\": [\"x\"]}}]}", 10000));
    session_want(s, 9400);
    CHECK(last_sent("\"units1\"") && last_sent("\"from\": 9400,"));
    char m[1024];
    snprintf(m, sizeof m, "{\"t\": \"history\", \"key\": \"units1\", \"what\": \"units\", \"from\": 9400, \"to\": 10000,"
             " \"since\": 100, %s \"units\": [{\"job\": \"J-3\", \"name\": \"t:old\", \"k\": 1, \"unit\": \"u\", \"w\": 2,"
             " \"rows\": [1, 2], \"from\": 9500, \"to\": 9900}]}",
             levels ? "\"levels\": [[9000, 12], [9700, 18]], \"jobs\": [{\"job\": \"J-3\", \"name\": \"t:old\","
                      " \"label\": \"perf\", \"came\": 9500, \"went\": 9900}]," : "");
    CHECK(hear(s, m, 10000) && !s->past.waiting && s->past.levelled == levels);
}

/* The budget's line as it was, in the two views of up to two hours (the owner, 2026-12-18). */
static void test_the_budget_as_it_was(void)
{
    session s;
    picture p = { 0 };
    stretch time = { .span = 600 };
    hear_levels(&s, true);
    plot_wants w = { s.state, &s.past, false, &time, 10000, 900, 460, 96, &THEME_LIGHT, count_letters, NULL, &s.colours };
    /* The rows go up to 18, and the line stands under the twelfth while the budget was 12. */
    box plot = lanes_layout(&p, &w);
    CHECK(text_shape(&p, "18") != NULL);
    const shape *twelve = ink_line(&p, plot.x + 3, plot.y + plot.h * 12 / 18 - 1);
    CHECK(twelve && twelve->at.x == plot.x && abs(twelve->at.w - plot.w / 2) <= 1);
    CHECK(!ink_line(&p, plot.x + plot.w - 3, plot.y + plot.h * 12 / 18 - 1));
    /* In the chart it is at 12, and then at 18. */
    plot = chart_layout(&p, &w);
    double a_lane = plot.h / (18 * 1.06);
    twelve = ink_line(&p, plot.x + 3, plot.y + plot.h - (int)(12 * a_lane + 0.5));
    const shape *more = ink_line(&p, plot.x + plot.w - 3, plot.y + plot.h - (int)(18 * a_lane + 0.5));
    CHECK(twelve && abs(twelve->at.w - plot.w / 2) <= 1 && more && abs(more->at.x - (plot.x + plot.w / 2)) <= 1);
    CHECK(!ink_line(&p, plot.x + plot.w - 3, plot.y + plot.h - (int)(12 * a_lane + 0.5)));
    past_free(&s.past);
    session_lost(&s);

    /* A Warden that does not say them: the line of now, all through. */
    hear_levels(&s, false);
    w.state = s.state;
    plot = chart_layout(&p, &w);
    a_lane = plot.h / (12 * 1.06);
    twelve = ink_line(&p, plot.x + 3, plot.y + plot.h - (int)(12 * a_lane + 0.5));
    CHECK(twelve && twelve->at.x == plot.x && twelve->at.w == plot.w);
    plot = lanes_layout(&p, &w);
    CHECK(text_shape(&p, "12") && !text_shape(&p, "13"));
    past_free(&s.past);
    session_lost(&s);
    picture_free(&p);
}

/* A time before now has a table of the jobs that were in it, added up; at now the table of now
   (the owner, 2026-12-18). */
static void test_the_jobs_of_a_time_before_now(void)
{
    session s;
    picture p = { 0 };
    stretch time = { .span = 540, .to = 9940, .still = true };
    char came[48], went[48];
    hear_levels(&s, true);
    plot_wants w = { s.state, &s.past, false, &time, 10000, 900, 460, 96, &THEME_LIGHT, count_letters, NULL, &s.colours };
    chart_layout(&p, &w);
    /* 400 s on two lanes of the 300 s of 12 and 240 s of 18 there were: 800 of 7920. */
    when_text(came, sizeof came, 9500, 9940, true);
    when_text(went, sizeof went, 9900, 9940, true);
    CHECK(text_shape(&p, "lane-time") && text_shape(&p, "J-3  t:old") && text_shape(&p, "perf"));
    CHECK(text_shape(&p, "13 min") && text_shape(&p, "10 %") && text_shape(&p, "1 / 0") && text_shape(&p, "all"));
    CHECK(text_shape(&p, came) && text_shape(&p, went));
    CHECK(!text_shape(&p, "here for") && !text_shape(&p, "J-5  t:now"));
    /* At now, the table of now. */
    time = (stretch){ .span = 540 };
    chart_layout(&p, &w);
    CHECK(text_shape(&p, "here for") && text_shape(&p, "J-5  t:now") && !text_shape(&p, "lane-time"));
    past_free(&s.past);
    session_lost(&s);
    picture_free(&p);
}

/* The queue is the one of now, and says so under a time before now (the owner, 2026-12-18). */
static void test_the_queue_is_of_now(void)
{
    session s;
    picture p = { 0 };
    stretch time = { .span = 540, .to = 9940, .still = true };
    hear_levels(&s, true);
    plot_wants w = { s.state, &s.past, false, &time, 10000, 900, 460, 96, &THEME_LIGHT, count_letters, NULL, &s.colours };
    lanes_layout(&p, &w);
    const shape *head = text_shape(&p, "Waiting now"), *job = text_shape(&p, "J-5  t:now");
    CHECK(head && job && job->at.y > head->at.y && job->colour == THEME_LIGHT.soft);
    time = (stretch){ .span = 540 };
    lanes_layout(&p, &w);
    job = text_shape(&p, "J-5  t:now");
    CHECK(!text_shape(&p, "Waiting now") && job && job->colour == THEME_LIGHT.ink);
    past_free(&s.past);
    session_lost(&s);
    picture_free(&p);
}

static void test_the_time_on_screen(void)
{
    /* On the way from jobs to projects and back it stops at two hours. */
    stretch l = { .span = 5000 };
    stretch_scale(&l, 2, SPAN_MOST, 0, 1e6);
    CHECK(near_to(l.span, SPAN_UNITS));
    stretch_scale(&l, 2, SPAN_MOST, 0, 1e6);
    CHECK(near_to(l.span, 2 * SPAN_UNITS));
    stretch_scale(&l, 1e3, SPAN_MOST, 0, 1e6);
    CHECK(near_to(l.span, DAY_MOST));
    stretch_scale(&l, 1e-3, SPAN_MOST, 0, 1e6);
    CHECK(near_to(l.span, SPAN_UNITS));
    l = (stretch){ .span = 600, .to = 500000, .still = true };
    stretch_show(&l, DAY_MOST, 1e6);
    CHECK(l.still && near_to(l.to - DAY_MOST / 2, 500000 - 300));
    stretch_show(&l, DAY_MOST, 500000);
    CHECK(!l.still);
    stretch t = { .span = 600 };
    CHECK(near_to(stretch_from(&t, 10000), 9400));
    stretch_move(&t, -0.5, 2800, 10000);
    CHECK(t.still && near_to(stretch_to(&t, 10050), 9700));     /* it stands while the clock goes */
    stretch_scale(&t, 0.5, SPAN_UNITS, 9250, 10050);
    CHECK(near_to(t.span, 300) && near_to(t.to, 9475));         /* 9250 is still a quarter in */
    stretch_move(&t, 10, 2850, 10050);
    CHECK(!t.still);
    stretch_move(&t, -100, 9000, 10050);
    CHECK(near_to(t.to, 9300));                                 /* no further than the record */
    stretch_scale(&t, 1e6, SPAN_UNITS, 9300, 10050);
    CHECK(near_to(t.span, SPAN_UNITS));
    t = (stretch){ .span = 100 };
    stretch_scale(&t, 0.01, SPAN_UNITS, 0, 10050);
    CHECK(near_to(t.span, SPAN_LEAST) && !t.still);
}

/* Which place in the series a job has. */
static int place_of(const colours *c, const char *id)
{
    for (int i = 0; i < SERIES; i++)
        if (job_colour(&THEME_DARK, c, id) == THEME_DARK.series[i])
            return i;
    return -1;
}

static void settle(colours *c, const char *state)
{
    json *v = parse(state);
    CHECK(v != NULL);
    colours_settle(c, v);
    json_free(v);
}

static void test_the_colours(void)
{
    colours c = { 0 };
    CHECK(place_of(NULL, "J-1") == 0 && place_of(&c, "J-9") == 0);
    CHECK(job_colour(&THEME_DARK, &c, NULL) == THEME_DARK.plain);
    /* J-34's own is J-26's, which runs; so it has the next, and J-35 the one after that. */
    settle(&c, "{\"jobs\": [{\"id\": \"J-26\"}]}");
    settle(&c, "{\"jobs\": [{\"id\": \"J-26\"}, {\"id\": \"J-34\"}, {\"id\": \"J-35\"}]}");
    CHECK(place_of(&c, "J-26") == 1 && place_of(&c, "J-34") == 2 && place_of(&c, "J-35") == 3);
    /* J-26 ends: its colour is free again. It keeps it, and so does J-34 keep its own. */
    settle(&c, "{\"jobs\": [{\"id\": \"J-34\"}, {\"id\": \"J-42\"}]}");
    CHECK(place_of(&c, "J-42") == 1 && place_of(&c, "J-34") == 2 && place_of(&c, "J-26") == 1);
    colours_clear(&c);
    /* Eight jobs that would all have one colour have eight; the ninth shares, and only with one. */
    settle(&c, "{\"jobs\": [{\"id\": \"J-1\"}, {\"id\": \"J-9\"}, {\"id\": \"J-17\"}, {\"id\": \"J-25\"}, {\"id\": \"J-33\"},"
               " {\"id\": \"J-41\"}, {\"id\": \"J-49\"}, {\"id\": \"J-57\"}, {\"id\": \"J-65\"}, {\"id\": \"J-73\"}]}");
    int seen[SERIES] = { 0 };
    static const char *const IDS[] = { "J-1", "J-9", "J-17", "J-25", "J-33", "J-41", "J-49", "J-57", "J-65", "J-73" };
    for (int i = 0; i < 10; i++)
        seen[place_of(&c, IDS[i])]++;
    for (int i = 0; i < SERIES; i++)
        CHECK(seen[i] == (i < 2 ? 2 : 1));
    colours_clear(&c);

    /* The conversation gives them, from the state and from the events, and forgets them with
       the Warden. */
    session s;
    session_begin(&s, catch_sent, NULL);
    session_opened(&s, 1000);
    CHECK(hear(&s, "{\"t\": \"state\", \"seq\": 1, \"at\": 1000, \"spec\": \"0.14\", \"jobs\": [{\"id\": \"J-26\"}]}", 1000));
    CHECK(hear(&s, "{\"t\": \"events\", \"seq\": 2, \"events\": [{\"e\": \"job\", \"job\": \"J-34\", \"id\": \"J-34\"}]}", 1001));
    CHECK(place_of(&s.colours, "J-26") == 1 && place_of(&s.colours, "J-34") == 2);
    /* Jobs that had ended before: in turn, first in the colours that none that runs has. */
    char past[256];
    session_want(&s, 900);
    snprintf(past, sizeof past, "{\"t\": \"history\", \"key\": \"units%d\", \"what\": \"units\", \"since\": 1, \"units\": ["
             "{\"job\": \"J-18\", \"k\": 1, \"unit\": \"u\", \"rows\": [1], \"from\": 950, \"to\": 960},"
             "{\"job\": \"J-20\", \"k\": 1, \"unit\": \"u\", \"rows\": [1], \"from\": 970, \"to\": 980}]}", s.past.asked);
    CHECK(hear(&s, past, 1002) && s.past.count == 2);
    CHECK(place_of(&s.colours, "J-18") == 3 && place_of(&s.colours, "J-20") == 4);
    session_want_none(&s);
    CHECK(place_of(&s.colours, "J-18") == 3);
    past_free(&s.past);
    session_lost(&s);
    CHECK(s.colours.given == NULL && place_of(&s.colours, "J-34") == 1);
}

/* With seven jobs running one colour is free, and the past is not all in that one, as it was after
   a swap of Warden under seven jobs (2026-12-29): sixteen jobs that had ended have each colour twice. */
static void test_the_colours_of_the_past(void)
{
    json *state = parse("{\"jobs\": [{\"id\": \"J-1\"}, {\"id\": \"J-2\"}, {\"id\": \"J-3\"}, {\"id\": \"J-4\"},"
                        " {\"id\": \"J-5\"}, {\"id\": \"J-6\"}, {\"id\": \"J-7\"}]}");
    for (int warden = 0; warden < 2; warden++) {
        colours c = { 0 };
        int seen[SERIES] = { 0 };
        colours_settle(&c, state);
        for (int n = 101; n < 117; n++) {
            char id[16];
            snprintf(id, sizeof id, "J-%d", n);
            if (!warden)
                colours_give(&c, state, id, NULL);
            int at = warden ? colours_earlier(&c, state, warden, id, NULL) : place_of(&c, id);
            CHECK(at >= 0 && at < SERIES);
            CHECK(n > 101 || at == 7);              /* the free one first */
            seen[at]++;
            if (warden)
                CHECK(colours_earlier(&c, state, warden, id, NULL) == at);
        }
        for (int i = 0; i < SERIES; i++)
            CHECK(seen[i] == 2);
        CHECK(place_of(&c, "J-1") == 0 && place_of(&c, "J-7") == 6);
        colours_clear(&c);
    }
    json_free(state);
}

/* The colour of an earlier Warden's job in the session's past. */
static unsigned earlier_colour(const session *s, int warden, const char *id)
{
    stretch time = { .span = 600 };
    plot_wants w = { s->state, &s->past, false, &time, 1000, 900, 460, 96, &THEME_LIGHT, count_letters, NULL, &s->colours };
    for (int i = 0; i < s->past.jobs; i++)
        if (s->past.job[i].warden == warden && strcmp(s->past.job[i].id, id) == 0)
            return past_colour(&w, i);
    CHECK(!"there is such a job");
    return 0;
}

/* A job that ran on across a swap of Warden has one colour on both sides (the owner, 2026-12-29):
   its number and its name are the same. */
static void test_a_job_across_a_swap(void)
{
    session s;
    char m[1024];
    session_begin(&s, catch_sent, NULL);
    session_opened(&s, 1000);
    CHECK(hear(&s, "{\"t\": \"state\", \"seq\": 1, \"at\": 1000, \"spec\": \"0.15\", \"jobs\": ["
                   "{\"id\": \"J-1\", \"name\": \"t:a\"}, {\"id\": \"J-9\", \"name\": \"t:b\"}]}", 1000));
    session_want(&s, 600);
    snprintf(m, sizeof m, "{\"t\": \"history\", \"key\": \"units%d\", \"since\": 1, \"units\": ["
#define RAN(id, name, warden, k) "{\"job\": \"" id "\", \"name\": \"" name "\", " warden "\"k\": " k ", \"unit\": \"u\"," \
                                 " \"rows\": [1], \"from\": 700, \"to\": 710}"
             RAN("J-17", "t:c", "\"warden\": 6, ", "1") "," RAN("J-17", "t:c", "\"warden\": 7, ", "1") ","
             RAN("J-9", "t:b", "\"warden\": 7, ", "1") "," RAN("J-1", "t:other", "\"warden\": 7, ", "1") ","
             RAN("J-25", "t:d", "\"warden\": 7, ", "1") "," RAN("J-33", "t:e", "\"warden\": 7, ", "1") ","
             RAN("J-25", "t:d", "", "2") "]}", s.past.asked);
#undef RAN
    CHECK(hear(&s, m, 1001) && s.past.jobs >= 7);
    const theme *t = &THEME_LIGHT;
    /* One that runs, and one that ran on and has ended since. */
    CHECK(earlier_colour(&s, 7, "J-9") == job_colour(t, &s.colours, "J-9"));
    CHECK(earlier_colour(&s, 7, "J-25") == job_colour(t, &s.colours, "J-25"));
    /* Another job that has the number only; and one that no longer ran under this Warden. */
    CHECK(earlier_colour(&s, 7, "J-1") != job_colour(t, &s.colours, "J-1"));
    CHECK(earlier_colour(&s, 7, "J-17") == earlier_colour(&s, 6, "J-17"));
    /* One that joins the new Warden after its past was read. */
    CHECK(hear(&s, "{\"t\": \"events\", \"seq\": 2, \"events\": [{\"e\": \"job\", \"job\": \"J-33\","
                   " \"id\": \"J-33\", \"name\": \"t:e\"}]}", 1002));
    CHECK(job_colour(t, &s.colours, "J-33") != job_colour(t, &s.colours, "J-1"));
    CHECK(job_colour(t, &s.colours, "J-33") != job_colour(t, &s.colours, "J-9"));
    CHECK(earlier_colour(&s, 7, "J-33") == job_colour(t, &s.colours, "J-33"));
    session_lost(&s);
    past_free(&s.past);
}

/* The jobs keep their colours as Warden is swapped with the window open, in whatever order they
   come back (the review of 0.33.0, LK-1). */
static void test_the_colours_through_a_swap(void)
{
    session s;
    char m[1024];
    const theme *t = &THEME_LIGHT;
    session_begin(&s, catch_sent, NULL);
    session_opened(&s, 1000);
    CHECK(hear(&s, "{\"t\": \"state\", \"seq\": 1, \"at\": 1000, \"spec\": \"0.15\", \"jobs\": ["
                   "{\"id\": \"J-1\", \"name\": \"t:a\"}, {\"id\": \"J-9\", \"name\": \"t:b\"},"
                   " {\"id\": \"J-17\", \"name\": \"t:c\"}, {\"id\": \"J-25\", \"name\": \"t:d\"}]}", 1000));
    unsigned a = job_colour(t, &s.colours, "J-1"), b = job_colour(t, &s.colours, "J-9");
    unsigned c = job_colour(t, &s.colours, "J-17"), d = job_colour(t, &s.colours, "J-25");
    CHECK(a == t->series[0] && b == t->series[1] && c == t->series[2] && d == t->series[3]);

    /* Twice, as a connection that is tried again is lost again. J-9 comes back first, beside a new
       job whose own colour is J-9's. */
    session_lost(&s);
    session_lost(&s);
    session_opened(&s, 1010);
    CHECK(hear(&s, "{\"t\": \"state\", \"seq\": 1, \"at\": 1010, \"spec\": \"0.15\", \"jobs\": ["
                   "{\"id\": \"J-26\", \"name\": \"t:new\"}, {\"id\": \"J-9\", \"name\": \"t:b\"}]}", 1010));
    CHECK(job_colour(t, &s.colours, "J-9") == b && job_colour(t, &s.colours, "J-26") != b);
    /* The past is read before J-17 is back: it has its colour there too, as J-25, which ended. */
    session_want(&s, 600);
    snprintf(m, sizeof m, "{\"t\": \"history\", \"key\": \"units%d\", \"since\": 1, \"units\": ["
             "{\"job\": \"J-17\", \"name\": \"t:c\", \"warden\": 7, \"k\": 1, \"unit\": \"u\", \"rows\": [1], \"from\": 700, \"to\": 710},"
             "{\"job\": \"J-25\", \"name\": \"t:d\", \"warden\": 7, \"k\": 1, \"unit\": \"u\", \"rows\": [1], \"from\": 700, \"to\": 710}]}",
             s.past.asked);
    CHECK(hear(&s, m, 1011));
    CHECK(earlier_colour(&s, 7, "J-17") == c && earlier_colour(&s, 7, "J-25") == d);
    CHECK(hear(&s, "{\"t\": \"events\", \"seq\": 2, \"events\": [{\"e\": \"job\", \"job\": \"J-17\","
                   " \"id\": \"J-17\", \"name\": \"t:c\"}]}", 1012));
    CHECK(job_colour(t, &s.colours, "J-17") == c && earlier_colour(&s, 7, "J-17") == c);

    /* A Warden that begins at J-1 again: another job there has no claim to J-9's colour, and one
       whose colour a running job has by now has another, so that no two share one. */
    session_lost(&s);
    session_opened(&s, 1020);
    CHECK(hear(&s, "{\"t\": \"state\", \"seq\": 1, \"at\": 1020, \"spec\": \"0.15\", \"jobs\": ["
                   "{\"id\": \"J-9\", \"name\": \"t:other\"}]}", 1020));
    CHECK(job_colour(t, &s.colours, "J-9") == a);
    CHECK(hear(&s, "{\"t\": \"events\", \"seq\": 2, \"events\": [{\"e\": \"job\", \"job\": \"J-1\","
                   " \"id\": \"J-1\", \"name\": \"t:a\"}]}", 1021));
    CHECK(job_colour(t, &s.colours, "J-1") != a);
    session_lost(&s);
    past_free(&s.past);
    colours_clear(&s.colours);
}

/* A job's number beyond any that Warden gives costs no memory (the review of 0.21.2, LK-7). */
static void test_a_job_number_out_of_all_bounds(void)
{
    colours c = { 0 };
    CHECK(job_number("J-99999999999") == 2147483647);
    settle(&c, "{\"jobs\": [{\"id\": \"J-2147483647\"}, {\"id\": \"J-99999999999\"}, {\"id\": \"J-7\"}]}");
    colours_give(&c, NULL, "J-2000000000", "t:x");
    CHECK(c.room <= 1000100);
    /* It has its number's own, and the others go by what it has. */
    CHECK(place_of(&c, "J-2147483647") == 6 && place_of(&c, "J-7") == 7);
    colours_clear(&c);
}

/* The titlebar's parts, at 96 and at 144 dots an inch. */
static void test_the_titlebar(void)
{
    titlebar strip = { 400, 96, 16, 8, false, false }, view = { 900, 144, 24, 11, true, false };
    box b = titlebar_button(&strip, BUTTON_CLOSE);
    CHECK(b.x == 364 && b.y == 0 && b.w == 36 && b.h == 32);
    CHECK(titlebar_button(&strip, BUTTON_MINIMISE).x == 328);
    CHECK(!titlebar_has(&strip, BUTTON_MAXIMISE) && !titlebar_has(&strip, NO_BUTTON));
    CHECK(titlebar_button_at(&strip, 363, 10) == BUTTON_MINIMISE && titlebar_button_at(&strip, 364, 10) == BUTTON_CLOSE);
    CHECK(titlebar_button_at(&strip, 327, 10) == NO_BUTTON && titlebar_button_at(&strip, 399, 32) == NO_BUTTON);
    CHECK(titlebar_button_at(&strip, 400, 10) == NO_BUTTON && titlebar_button_at(&strip, 380, -1) == NO_BUTTON);
    b = titlebar_head(&strip);
    CHECK(b.x == 32 && b.x + b.w == 320 && b.h == 32);
    CHECK(titlebar_button(&view, BUTTON_CLOSE).x == 846 && titlebar_button(&view, BUTTON_MAXIMISE).x == 792);
    CHECK(titlebar_button(&view, BUTTON_MINIMISE).x == 738 && titlebar_height(&view) == 48);
    CHECK(titlebar_button_at(&view, 800, 47) == BUTTON_MAXIMISE);
    titlebar narrow = { 60, 96, 16, 8, true, false };
    CHECK(titlebar_head(&narrow).w == 0);

    /* The top edge resizes over the whole of the frame's thickness, as the bottom one does, and
       above the buttons and the icon too; its corners as far as Windows' at the bottom. */
    CHECK(titlebar_at(&strip, 200, 0) == TITLEBAR_TOP && titlebar_at(&strip, 200, 7) == TITLEBAR_TOP);
    CHECK(titlebar_at(&strip, 200, 8) == TITLEBAR_MOVES && titlebar_at(&strip, 200, 31) == TITLEBAR_MOVES);
    CHECK(titlebar_at(&strip, 200, 32) == TITLEBAR_BELOW);
    CHECK(titlebar_at(&strip, 370, 7) == TITLEBAR_TOP && titlebar_at(&strip, 370, 8) == TITLEBAR_BUTTON);
    CHECK(titlebar_at(&strip, 20, 7) == TITLEBAR_TOP && titlebar_at(&strip, 20, 8) == TITLEBAR_MENU);
    CHECK(titlebar_at(&strip, 27, 8) == TITLEBAR_MENU && titlebar_at(&strip, 28, 8) == TITLEBAR_MOVES);
    CHECK(titlebar_at(&view, 15, 10) == TITLEBAR_TOP_LEFT && titlebar_at(&view, 16, 10) == TITLEBAR_TOP);
    CHECK(titlebar_at(&view, 884, 10) == TITLEBAR_TOP_RIGHT && titlebar_at(&view, 883, 10) == TITLEBAR_TOP);
    /* Maximised, nothing resizes: a button works up to the screen's edge. */
    view.zoomed = true;
    CHECK(titlebar_at(&view, 899, 0) == TITLEBAR_BUTTON && titlebar_at(&view, 0, 0) == TITLEBAR_MENU);
    CHECK(titlebar_at(&view, 400, 0) == TITLEBAR_MOVES);
}

/* Two facts that each have one home (LO-6): the backstop is the last of a grant's rows, as they
   are listed, and what a unit is expected to take. */
static void test_the_backstop_and_the_expected_time(void)
{
    json *g = parse("{\"rows\": [3, 7, 6], \"backstop\": 2}");
    CHECK(state_backstop(g) == (1ULL << 6 | 1ULL << 5));    /* lanes 7 and 6, not 3 */
    json_free(g);
    g = parse("{\"rows\": [1, 2], \"backstop\": 5}");
    CHECK(state_backstop(g) == 3);
    json_free(g);
    g = parse("{\"rows\": [1, 65, 2], \"backstop\": 2}");
    CHECK(state_backstop(g) == 2);                          /* lane 65 left out */
    json_free(g);
    g = parse("{\"rows\": [1, 2]}");
    CHECK(state_backstop(g) == 0 && state_backstop(NULL) == 0);
    json_free(g);

    json *u = parse("{\"times\": {\"a\": [38.2, 51], \"b\": [null, 40], \"c\": []}}");
    CHECK(state_expected(u, "a") == 38.2);
    CHECK(state_expected(u, "b") == -1 && state_expected(u, "c") == -1);
    CHECK(state_expected(u, "d") == -1 && state_expected(u, NULL) == -1 && state_expected(NULL, "a") == -1);
    json_free(u);
}

static void test_words(void)
{
    char t[32];
    CHECK(job_number("J-11") == 11 && job_number(NULL) == 0);
    CHECK(ink_on(0xFFFFFF) == 0x191919 && ink_on(0x000000) == 0xFFFFFF);
    span_text(t, sizeof t, 38.2);
    CHECK(strcmp(t, "38 s") == 0);
    span_text(t, sizeof t, 240);
    CHECK(strcmp(t, "4 min") == 0);
    span_text(t, sizeof t, 5400);
    CHECK(strcmp(t, "1.5 h") == 0);
}

int main(int count, char **word)
{
    if (count != 2) {
        puts("usage: lookout_tests FOLDER");
        return 2;
    }
    test_reader();
    test_the_reader_s_limits(word[1]);
    test_the_state_is_the_python_monitor_s(word[1]);
    test_the_conversation();
    test_the_past();
    test_the_strip(word[1]);
    test_what_held_lanes(word[1]);
    test_the_larger_views(word[1]);
    test_a_backstop();
    test_the_brake_in_the_larger_views();
    test_what_kept_the_machine_busy();
    test_a_unit_that_may_hang();
    test_a_strip_cell_shows_two_digits();
    test_the_brake_dots_the_free_lanes();
    test_a_state_in_the_middle();
    test_a_view_opened_later();
    test_the_far_past();
    test_a_day();
    test_the_budget_as_it_was();
    test_the_jobs_of_a_time_before_now();
    test_the_queue_is_of_now();
    test_the_time_on_screen();
    test_the_colours();
    test_the_colours_of_the_past();
    test_a_job_across_a_swap();
    test_the_colours_through_a_swap();
    test_a_job_number_out_of_all_bounds();
    test_the_titlebar();
    test_the_backstop_and_the_expected_time();
    test_words();
    test_generated_watches("build/generated.jsonl");
    printf("%d checks, %d not as they should be\n", checks, faults);
    return faults ? 1 : 0;
}
