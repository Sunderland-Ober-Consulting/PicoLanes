/* A small JSON reader and the tree it gives. Warden's messages are JSON (spec/monitor.md), and
   the state a monitor holds is kept as such a tree, so that a member this program does not know
   is carried along and not lost. Text is UTF-8 throughout. No window, no Windows header. */

#ifndef LOOKOUT_JSON_H
#define LOOKOUT_JSON_H

#include <stdbool.h>
#include <stddef.h>

typedef enum { JSON_NULL, JSON_FALSE, JSON_TRUE, JSON_NUMBER, JSON_STRING, JSON_ARRAY, JSON_OBJECT } json_type;

typedef struct json json;
struct json {
    json_type type;
    double number;      /* JSON_NUMBER */
    char *string;       /* JSON_STRING; never holds a NUL inside: \u0000 is read as U+FFFD */
    char *key;          /* the member's name, when this value is in an object; else NULL */
    json **item;        /* the values of an array, or the members of an object, in order */
    size_t count, room;
};

/* The one value that `text` is, or NULL if it is not exactly one JSON value. */
json *json_parse(const char *text, size_t length);
void json_free(json *v);

json *json_new(json_type type);
json *json_new_number(double number);
json *json_new_string(const char *string);

/* Reading. Each takes a NULL or a value of another type and then finds nothing. */
json *json_get(const json *object, const char *key);
const char *json_get_string(const json *object, const char *key);           /* or NULL */
double json_get_number(const json *object, const char *key, double otherwise);
bool json_get_true(const json *object, const char *key);
json *json_get_array(const json *object, const char *key);                  /* or NULL */
size_t json_count(const json *v);                                           /* 0 for no list */
bool json_is(const json *v, json_type type);
bool json_is_text(const json *v, const char *string);

/* Changing. A value given to one of these is the tree's from then on; one taken out is the
   caller's. */
void json_put(json *object, const char *key, json *value);      /* adds it, or replaces it */
json *json_take(json *object, const char *key);                 /* or NULL */
void json_insert(json *array, size_t at, json *value);
json *json_remove(json *v, size_t at);

/* Whether two values are the same: members in any order, numbers within `slack`. */
bool json_same(const json *a, const json *b, double slack);

/* Memory that is there, or the program ends. */
void *json_room(void *old, size_t bytes);
/* Called, if set, before json_room ends the program for want of memory: a window program has no
   standard error to say it on (the review of 0.17.2, LO-9). */
extern void (*json_no_memory)(void);
char *json_copy_text(const char *string);

#endif
