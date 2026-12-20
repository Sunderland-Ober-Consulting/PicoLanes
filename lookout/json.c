#include "json.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define DEEPEST 64      /* values within values; Warden's state has seven or so */

void (*json_no_memory)(void);

void *json_room(void *old, size_t bytes)
{
    void *p = realloc(old, bytes ? bytes : 1);
    if (!p) {
        if (json_no_memory)
            json_no_memory();
        fputs("lookout: out of memory\n", stderr);
        abort();
    }
    return p;
}

char *json_copy_text(const char *string)
{
    size_t n = strlen(string) + 1;
    return memcpy(json_room(NULL, n), string, n);
}

json *json_new(json_type type)
{
    json *v = json_room(NULL, sizeof *v);
    memset(v, 0, sizeof *v);
    v->type = type;
    return v;
}

json *json_new_number(double number)
{
    json *v = json_new(JSON_NUMBER);
    v->number = number;
    return v;
}

json *json_new_string(const char *string)
{
    json *v = json_new(JSON_STRING);
    v->string = json_copy_text(string);
    return v;
}

void json_free(json *v)
{
    if (!v)
        return;
    for (size_t i = 0; i < v->count; i++)
        json_free(v->item[i]);
    free(v->item);
    free(v->string);
    free(v->key);
    free(v);
}

/* ------------------------------------------------------------------ the tree */

static bool holds(const json *v)
{
    return v && (v->type == JSON_ARRAY || v->type == JSON_OBJECT);
}

void json_insert(json *v, size_t at, json *value)
{
    if (v->count == v->room) {
        v->room = v->room ? v->room * 2 : 8;
        v->item = json_room(v->item, v->room * sizeof *v->item);
    }
    if (at > v->count)
        at = v->count;
    memmove(v->item + at + 1, v->item + at, (v->count - at) * sizeof *v->item);
    v->item[at] = value;
    v->count++;
}

json *json_remove(json *v, size_t at)
{
    json *out = v->item[at];
    v->count--;
    memmove(v->item + at, v->item + at + 1, (v->count - at) * sizeof *v->item);
    free(out->key);
    out->key = NULL;
    return out;
}

/* Where the member of that name is, or `count` if there is none. */
static size_t place(const json *object, const char *key)
{
    size_t i = 0;
    while (i < object->count && strcmp(object->item[i]->key, key) != 0)
        i++;
    return i;
}

json *json_get(const json *object, const char *key)
{
    if (!object || object->type != JSON_OBJECT)
        return NULL;
    size_t i = place(object, key);
    return i < object->count ? object->item[i] : NULL;
}

void json_put(json *object, const char *key, json *value)
{
    /* The copy is made first: `key` may be the name of the value that is replaced. */
    char *name = json_copy_text(key);
    size_t i = place(object, name);
    free(value->key);
    value->key = name;
    if (i < object->count) {
        json_free(object->item[i]);
        object->item[i] = value;
    } else {
        json_insert(object, i, value);
    }
}

json *json_take(json *object, const char *key)
{
    if (!object || object->type != JSON_OBJECT)
        return NULL;
    size_t i = place(object, key);
    return i < object->count ? json_remove(object, i) : NULL;
}

const char *json_get_string(const json *object, const char *key)
{
    const json *v = json_get(object, key);
    return json_is(v, JSON_STRING) ? v->string : NULL;
}

double json_get_number(const json *object, const char *key, double otherwise)
{
    const json *v = json_get(object, key);
    return json_is(v, JSON_NUMBER) ? v->number : otherwise;
}

bool json_get_true(const json *object, const char *key)
{
    return json_is(json_get(object, key), JSON_TRUE);
}

json *json_get_array(const json *object, const char *key)
{
    json *v = json_get(object, key);
    return json_is(v, JSON_ARRAY) ? v : NULL;
}

size_t json_count(const json *v)
{
    return holds(v) ? v->count : 0;
}

bool json_is(const json *v, json_type type)
{
    return v && v->type == type;
}

bool json_is_text(const json *v, const char *string)
{
    return json_is(v, JSON_STRING) && string && strcmp(v->string, string) == 0;
}

bool json_same(const json *a, const json *b, double slack)
{
    if (!a || !b)
        return a == b;
    if (a->type != b->type)
        return false;
    switch (a->type) {
    case JSON_NUMBER:
        return fabs(a->number - b->number) <= slack;
    case JSON_STRING:
        return strcmp(a->string, b->string) == 0;
    case JSON_ARRAY:
    case JSON_OBJECT:
        if (a->count != b->count)
            return false;
        for (size_t i = 0; i < a->count; i++) {
            const json *other = a->type == JSON_ARRAY ? b->item[i] : json_get(b, a->item[i]->key);
            if (!json_same(a->item[i], other, slack))
                return false;
        }
        return true;
    default:
        return true;
    }
}

/* ------------------------------------------------------------------ the reader */

typedef struct { const char *at, *end; } reader;

static void blanks(reader *r)
{
    while (r->at < r->end && (*r->at == ' ' || *r->at == '\t' || *r->at == '\n' || *r->at == '\r'))
        r->at++;
}

static bool word(reader *r, const char *w)
{
    size_t n = strlen(w);
    if ((size_t)(r->end - r->at) < n || memcmp(r->at, w, n) != 0)
        return false;
    r->at += n;
    return true;
}

static bool digit(const reader *r)
{
    return r->at < r->end && *r->at >= '0' && *r->at <= '9';
}

static json *number(reader *r)
{
    const char *from = r->at;
    if (r->at < r->end && *r->at == '-')
        r->at++;
    if (!digit(r))
        return NULL;
    if (*r->at == '0')
        r->at++;
    else
        while (digit(r))
            r->at++;
    if (r->at < r->end && *r->at == '.') {
        r->at++;
        if (!digit(r))
            return NULL;
        while (digit(r))
            r->at++;
    }
    if (r->at < r->end && (*r->at == 'e' || *r->at == 'E')) {
        r->at++;
        if (r->at < r->end && (*r->at == '+' || *r->at == '-'))
            r->at++;
        if (!digit(r))
            return NULL;
        while (digit(r))
            r->at++;
    }
    /* `strtod` wants an end, and the text may have none. No number of Warden's is this long. */
    char digits[64];
    size_t n = (size_t)(r->at - from);
    if (n >= sizeof digits)
        return NULL;
    memcpy(digits, from, n);
    digits[n] = 0;
    /* One too large for a double, as 1e999, would be read as infinite, which nothing here expects. */
    double is = strtod(digits, NULL);
    return isfinite(is) ? json_new_number(is) : NULL;
}

static bool hex4(reader *r, unsigned *out)
{
    if (r->end - r->at < 4)
        return false;
    *out = 0;
    for (int i = 0; i < 4; i++) {
        char c = *r->at++;
        unsigned d;
        if (c >= '0' && c <= '9')
            d = (unsigned)(c - '0');
        else if (c >= 'a' && c <= 'f')
            d = (unsigned)(c - 'a') + 10;
        else if (c >= 'A' && c <= 'F')
            d = (unsigned)(c - 'A') + 10;
        else
            return false;
        *out = *out * 16 + d;
    }
    return true;
}

static char *put_utf8(char *to, unsigned c)
{
    if (c < 0x80) {
        *to++ = (char)c;
    } else if (c < 0x800) {
        *to++ = (char)(0xC0 | c >> 6);
        *to++ = (char)(0x80 | (c & 0x3F));
    } else if (c < 0x10000) {
        *to++ = (char)(0xE0 | c >> 12);
        *to++ = (char)(0x80 | (c >> 6 & 0x3F));
        *to++ = (char)(0x80 | (c & 0x3F));
    } else {
        *to++ = (char)(0xF0 | c >> 18);
        *to++ = (char)(0x80 | (c >> 12 & 0x3F));
        *to++ = (char)(0x80 | (c >> 6 & 0x3F));
        *to++ = (char)(0x80 | (c & 0x3F));
    }
    return to;
}

/* The character of a \u escape, the reader past its `u`. Half of a surrogate pair, or a NUL,
   which no C string can hold, is read as U+FFFD. */
static bool escaped(reader *r, unsigned *c)
{
    if (!hex4(r, c))
        return false;
    if (*c >= 0xD800 && *c < 0xDC00 && r->end - r->at >= 6 && r->at[0] == '\\' && r->at[1] == 'u') {
        reader after = { r->at + 2, r->end };
        unsigned low;
        if (hex4(&after, &low) && low >= 0xDC00 && low < 0xE000) {
            *c = 0x10000 + ((*c - 0xD800) << 10) + (low - 0xDC00);
            r->at = after.at;
            return true;
        }
    }
    if (*c == 0 || (*c >= 0xD800 && *c < 0xE000))
        *c = 0xFFFD;
    return true;
}

/* The text of a string, the reader at its opening quote; NULL if it is not one. */
static char *string(reader *r)
{
    if (r->at >= r->end || *r->at != '"')
        return NULL;
    const char *close = ++r->at;
    while (close < r->end && *close != '"')
        close += *close == '\\' ? 2 : 1;
    if (close >= r->end)
        return NULL;
    /* No escape is shorter than what it stands for: \uXXXX is six, and gives three at most. */
    char *out = json_room(NULL, (size_t)(close - r->at) + 1), *to = out;
    while (r->at < close) {
        unsigned char c = (unsigned char)*r->at++;
        if (c < 0x20)
            goto bad;
        if (c != '\\') {
            *to++ = (char)c;
            continue;
        }
        switch (*r->at++) {
        case '"':  *to++ = '"'; break;
        case '\\': *to++ = '\\'; break;
        case '/':  *to++ = '/'; break;
        case 'b':  *to++ = '\b'; break;
        case 'f':  *to++ = '\f'; break;
        case 'n':  *to++ = '\n'; break;
        case 'r':  *to++ = '\r'; break;
        case 't':  *to++ = '\t'; break;
        case 'u': {
            reader in = { r->at, close };
            unsigned u;
            if (!escaped(&in, &u))
                goto bad;
            r->at = in.at;
            to = put_utf8(to, u);
            break;
        }
        default:
            goto bad;
        }
    }
    *to = 0;
    r->at = close + 1;
    return out;
bad:
    free(out);
    return NULL;
}

static json *value(reader *r, int depth);

static json *many(reader *r, int depth, json_type type)
{
    char close = type == JSON_ARRAY ? ']' : '}';
    json *v = json_new(type);
    r->at++;
    blanks(r);
    if (r->at < r->end && *r->at == close) {
        r->at++;
        return v;
    }
    for (;;) {
        char *key = NULL;
        blanks(r);
        if (type == JSON_OBJECT) {
            key = string(r);
            blanks(r);
            if (!key || r->at >= r->end || *r->at != ':') {
                free(key);
                break;
            }
            r->at++;
        }
        json *one = value(r, depth + 1);
        if (!one) {
            free(key);
            break;
        }
        /* A name said twice has both here, and the first is found. Warden says none twice. */
        one->key = key;
        json_insert(v, v->count, one);
        blanks(r);
        if (r->at >= r->end)
            break;
        char c = *r->at++;
        if (c == close)
            return v;
        if (c != ',')
            break;
    }
    json_free(v);
    return NULL;
}

static json *value(reader *r, int depth)
{
    if (depth > DEEPEST)
        return NULL;
    blanks(r);
    if (r->at >= r->end)
        return NULL;
    switch (*r->at) {
    case '[':
        return many(r, depth, JSON_ARRAY);
    case '{':
        return many(r, depth, JSON_OBJECT);
    case '"': {
        char *s = string(r);
        if (!s)
            return NULL;
        json *v = json_new(JSON_STRING);
        v->string = s;
        return v;
    }
    case 'n':
        return word(r, "null") ? json_new(JSON_NULL) : NULL;
    case 't':
        return word(r, "true") ? json_new(JSON_TRUE) : NULL;
    case 'f':
        return word(r, "false") ? json_new(JSON_FALSE) : NULL;
    default:
        return number(r);
    }
}

json *json_parse(const char *text, size_t length)
{
    reader r = { text, text + length };
    json *v = value(&r, 0);
    blanks(&r);
    if (v && r.at != r.end) {
        json_free(v);
        v = NULL;
    }
    return v;
}
