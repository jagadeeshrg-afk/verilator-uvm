/*
 * Debug navigation for GTKWave.
 *
 *   z / Z   zoom in / out around the primary marker, one step per press
 *   f       zoom full: the whole dump in the window
 *   t       trace the driver of the selected signal at the marker
 *   Driver, Load and Trace Driver items on the signal popup menu
 *   a source window (gtkwave::showSource) that shows the values of the
 *   source's signals at the primary marker and follows the marker; when it
 *   shows a signal's driver, a marker move traces that signal again, so the
 *   line is the one driving it at the marker
 *
 * GTKWave knows the waveforms but not the design, so the answers come from a
 * Tcl script: the keys and menu items set the gtkwave::cbTraceDriver,
 * gtkwave::cbShowDrivers and gtkwave::cbShowLoads callback variables to
 * [list MARKER NAME ?NAME ...?], and the script replies by adding signals and
 * calling gtkwave::showSource; a marker move sets gtkwave::cbTraceDriverView
 * to [list MARKER NAME], and the script calls gtkwave::showSource only.  The
 * ODS toolkit's GTKWave session is one such script.  Optional enum names for
 * the values: the Tcl dict gtkwave::sourceValueNames, {signal {value name ...} ...}.
 *
 * This program is free software; you can redistribute it and/or
 * modify it under the terms of the GNU General Public License
 * as published by the Free Software Foundation; either version 2
 * of the License, or (at your option) any later version.
 */

#include <config.h>
#include "globals.h"
#include <gtk/gtk.h>
#include <gdk/gdkkeysyms.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#include "gtk23compat.h"
#include "analyzer.h"
#include "tree.h"
#include "symbol.h"
#include "vcd.h"
#include "lx2.h"
#include "bsearch.h"
#include "baseconvert.h"
#include "hierpack.h"
#include "status.h"
#include "zoombuttons.h"
#include "currenttime.h"
#include "tcl_helper.h"
#include "srcview.h"

#define SRCVIEW_MAX_NAMES	32	/* signals sent per Driver / Load request */
#define SRCVIEW_MAX_VALUE	40	/* characters of a value shown in the source */
#define SRCVIEW_MAX_HISTORY	64	/* Back steps kept */


/* ------------------------------------------------------------------ */
/* keys                                                                */
/* ------------------------------------------------------------------ */

static gboolean srcview_focus_takes_text(void)
{
GtkWidget *focus = NULL;

if(GLOBALS->filter_entry && gtk_widget_has_focus(GLOBALS->filter_entry))
	{
	return(TRUE);
	}

if(GLOBALS->mainwindow && GTK_IS_WINDOW(GLOBALS->mainwindow))
	{
	focus = gtk_window_get_focus(GTK_WINDOW(GLOBALS->mainwindow));
	}

return(focus && (GTK_IS_EDITABLE(focus) || GTK_IS_TEXT_VIEW(focus)));
}


static void srcview_zoom(gboolean zoom_in)
{
char old_center = GLOBALS->do_zoom_center;

GLOBALS->do_zoom_center = 1;	/* around the marker (the window's middle without one) */
if(zoom_in)
	{
	service_zoom_in(NULL, NULL);
	}
	else
	{
	service_zoom_out(NULL, NULL);
	}
GLOBALS->do_zoom_center = old_center;
}


gboolean srcview_keypress(GdkEventKey *event)
{
guint key;
gboolean shift;

if(!GLOBALS || !event || (event->type != GDK_KEY_PRESS)) return(FALSE);
if(event->state & (GDK_CONTROL_MASK|GDK_MOD1_MASK|GDK_SUPER_MASK|GDK_HYPER_MASK|GDK_META_MASK)) return(FALSE);

key = gdk_keyval_to_lower(event->keyval);
if((key != GDK_KEY_z) && (key != GDK_KEY_f) && (key != GDK_KEY_t)) return(FALSE);
if(srcview_focus_takes_text()) return(FALSE);

shift = (event->state & GDK_SHIFT_MASK) != 0;
if(key == GDK_KEY_z)
	{
	srcview_zoom(!shift);		/* z in, Shift+Z out */
	return(TRUE);
	}

if(shift) return(FALSE);		/* Shift+F and Shift+T are left alone */

if(key == GDK_KEY_f)
	{
	service_zoom_full(NULL, NULL);
	}
	else
	{
	srcview_trace_selected();
	}

return(TRUE);
}


/* ------------------------------------------------------------------ */
/* signal names and the Tcl side                                       */
/* ------------------------------------------------------------------ */

/* drop a trailing [msb:lsb] range; a single-bit [n] select stays */
static void srcview_strip_range(char *s)
{
size_t len;
char *lb;

if(!s) return;
len = strlen(s);
if((len < 4) || (s[len-1] != ']')) return;

lb = strrchr(s, '[');
if(lb && (lb != s) && strchr(lb, ':'))
	{
	*lb = 0;
	}
}


/* full hierarchical name of a trace without its range (g_free it), NULL for
   blank and comment traces */
static char *srcview_trace_name(Trptr t)
{
char *rv = NULL;

if(!t || (t->flags & (TR_BLANK|TR_ANALOG_BLANK_STRETCH))) return(NULL);

if(t->vector)
	{
	if(t->n.vec && t->n.vec->bvname) rv = g_strdup(t->n.vec->bvname);
	}
	else if(t->n.nd && t->n.nd->nname)
	{
	int was_packed = HIER_DEPACK_ALLOC;
	char *nm = hier_decompress_flagged(t->n.nd->nname, &was_packed);

	rv = g_strdup(nm);
	if(was_packed) free_2(nm);
	}

srcview_strip_range(rv);
return(rv);
}


#if defined(HAVE_LIBTCL)
static gboolean srcview_has_tcl_handler(const char *var)
{
char *cmd = g_strdup_printf("trace info variable ::%s", var);
gboolean rc = FALSE;

if(Tcl_Eval(GLOBALS->interp, cmd) == TCL_OK)
	{
	const char *res = Tcl_GetStringResult(GLOBALS->interp);
	rc = (res && *res);
	}
Tcl_ResetResult(GLOBALS->interp);
g_free(cmd);

return(rc);
}
#endif


/* ------------------------------------------------------------------ */
/* messages                                                            */
/* ------------------------------------------------------------------ */

/* The GTK3 toolbar interface has no status area (status_text writes to
   stderr there), so messages also go to a label at the end of the toolbar:
   the latest one, its first line, with the whole text as the tooltip. */
static GtkWidget *sv_status_label;

static void srcview_status_label(const char *msg)
{
GtkWidget *tb = GLOBALS ? GLOBALS->missing_file_toolbar : NULL;
char *line, *all;

if(!msg || !tb || !GTK_IS_TOOLBAR(tb)) return;

if(!sv_status_label)
	{
	GtkToolItem *ti = gtk_tool_item_new();

	sv_status_label = gtk_label_new(NULL);
	gtk_label_set_ellipsize(GTK_LABEL(sv_status_label), PANGO_ELLIPSIZE_END);
#if GTK_CHECK_VERSION(3,16,0)
	gtk_label_set_xalign(GTK_LABEL(sv_status_label), 0.0);
#endif
#if GTK_CHECK_VERSION(3,12,0)
	gtk_widget_set_margin_start(sv_status_label, 12);
#endif
	gtk_container_add(GTK_CONTAINER(ti), sv_status_label);
	gtk_tool_item_set_expand(ti, TRUE);
	gtk_toolbar_insert(GTK_TOOLBAR(tb), ti, -1);
	gtk_widget_show_all(GTK_WIDGET(ti));
	g_object_add_weak_pointer(G_OBJECT(sv_status_label), (gpointer *)&sv_status_label);
	}

line = g_strndup(msg, strcspn(msg, "\n"));
all = g_strstrip(g_strdup(msg));
gtk_label_set_text(GTK_LABEL(sv_status_label), line);
gtk_widget_set_tooltip_text(sv_status_label, all);
g_free(line);
g_free(all);
}


/* a message for the user: GTKWave's status area (stderr in the toolbar
   interface) and the toolbar label */
static void srcview_message(const char *msg)
{
status_text((char *)msg);
srcview_status_label(msg);
}


/* hand [list ARGV...] to the script that watches the callback variable VAR;
   QUIET: no messages when nothing can answer (the source window following
   the marker) */
static void srcview_fire_ex(const char *var, int argc, const char **argv, gboolean quiet)
{
#if defined(HAVE_LIBTCL)
char *value;

if(!GLOBALS->interp)
	{
	if(!quiet) srcview_message("Tcl is not running in this GTKWave.\n");
	return;
	}

if(GLOBALS->in_tcl_callback)
	{
	if(!quiet) srcview_message("A Tcl script is still running; try again.\n");
	return;
	}

if(!srcview_has_tcl_handler(var))
	{
	if(!quiet) srcview_message("Driver and load tracing come from the ODS session: open the waves with 'ods.py gtkwave' (or 'make ods-gtkwave').\n");
	return;
	}

value = Tcl_Merge(argc, argv);
gtkwavetcl_setvar(var, value, WAVE_TCLCB_FLAGS_NONE);
Tcl_Free(value);
#else
(void)var;
(void)argc;
(void)argv;
if(!quiet) srcview_message("This GTKWave has no Tcl, so driver and load tracing are not available.\n");
#endif
}


static void srcview_fire(const char *var, int argc, const char **argv)
{
srcview_fire_ex(var, argc, argv, FALSE);
}


/* the trace request being answered: gtkwave::showSource called meanwhile
   shows SIG's driver at TIME, which the window then follows when the marker
   moves; VIEW: a follow request, which the Back history does not keep */
static char *sv_tracing_sig;
static TimeType sv_tracing_time;
static gboolean sv_tracing_view;

static void srcview_fire_trace(const char *var, TimeType t, const char *sig, gboolean view)
{
char tbuf[64];
const char *argv[2];
char *s = g_strdup(sig);

sprintf(tbuf, TTFormat, t);
argv[0] = tbuf;
argv[1] = s;

sv_tracing_sig = s;
sv_tracing_time = t;
sv_tracing_view = view;
srcview_fire_ex(var, 2, argv, view);
sv_tracing_sig = NULL;
sv_tracing_view = FALSE;

g_free(s);
}


void srcview_trace_selected(void)
{
Trptr t;
char *nm = NULL;

if(!GLOBALS) return;

for(t=GLOBALS->traces.first;t && !nm;t=t->t_next)
	{
	if(t->flags & TR_HIGHLIGHT) nm = srcview_trace_name(t);
	}

if(!nm)
	{
	srcview_message("t: click a signal name first, then press t.\n");
	return;
	}

if(GLOBALS->tims.marker < 0)
	{
	srcview_message("t: click in the waves to set the marker, then press t.\n");
	g_free(nm);
	return;
	}

srcview_fire_trace(WAVE_TCLCB_TRACE_DRIVER, GLOBALS->tims.marker, nm, FALSE);
g_free(nm);
}


static void srcview_fire_highlighted(const char *var, const char *what)
{
GPtrArray *argv;
Trptr t;
char tbuf[64];

if(!GLOBALS) return;

argv = g_ptr_array_new_with_free_func(g_free);
sprintf(tbuf, TTFormat, GLOBALS->tims.marker);
g_ptr_array_add(argv, g_strdup(tbuf));

for(t=GLOBALS->traces.first;t && (argv->len <= SRCVIEW_MAX_NAMES);t=t->t_next)
	{
	if(t->flags & TR_HIGHLIGHT)
		{
		char *nm = srcview_trace_name(t);
		if(nm) g_ptr_array_add(argv, nm);
		}
	}

if(argv->len < 2)
	{
	char *msg = g_strdup_printf("%s: right-click a signal name.\n", what);
	srcview_message(msg);
	g_free(msg);
	}
	else
	{
	srcview_fire(var, (int)argv->len, (const char **)argv->pdata);
	}

g_ptr_array_free(argv, TRUE);
}


void srcview_menu_drivers(gpointer null_data, guint callback_action, GtkWidget *widget)
{
(void)null_data;
(void)callback_action;
(void)widget;

srcview_fire_highlighted(WAVE_TCLCB_SHOW_DRIVERS, "Driver");
}


void srcview_menu_loads(gpointer null_data, guint callback_action, GtkWidget *widget)
{
(void)null_data;
(void)callback_action;
(void)widget;

srcview_fire_highlighted(WAVE_TCLCB_SHOW_LOADS, "Load");
}


void srcview_menu_trace(gpointer null_data, guint callback_action, GtkWidget *widget)
{
(void)null_data;
(void)callback_action;
(void)widget;

srcview_trace_selected();
}


/* ------------------------------------------------------------------ */
/* signal lookup and values                                            */
/* ------------------------------------------------------------------ */

static GHashTable *sv_facs;		/* name without range -> facs index + 1 */
static void *sv_facs_ctx, *sv_facs_ptr;
static int sv_facs_num = -1;

static void srcview_facs_hash(void)
{
int i;

if(sv_facs && (sv_facs_ctx == (void *)GLOBALS) && (sv_facs_ptr == (void *)GLOBALS->facs) &&
	(sv_facs_num == GLOBALS->numfacs))
	{
	return;
	}

if(sv_facs) g_hash_table_destroy(sv_facs);
sv_facs = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, NULL);
sv_facs_ctx = GLOBALS;
sv_facs_ptr = GLOBALS->facs;
sv_facs_num = GLOBALS->numfacs;

for(i=0;GLOBALS->facs && (i<GLOBALS->numfacs);i++)
	{
	struct symbol *s = GLOBALS->facs[i];
	int was_packed = HIER_DEPACK_ALLOC;
	char *nm, *key;

	if(!s || !s->name || !s->n) continue;

	nm = hier_decompress_flagged(s->name, &was_packed);
	key = g_strdup(nm);
	if(was_packed) free_2(nm);
	srcview_strip_range(key);

	if(g_hash_table_contains(sv_facs, key))
		{
		g_free(key);
		}
		else
		{
		g_hash_table_insert(sv_facs, key, GINT_TO_POINTER(i+1));
		}
	}
}


static int srcview_make_harray(nptr nd)
{
hptr histpnt, *harray;
int histcount = 0, i;

for(histpnt=&(nd->head);histpnt;histpnt=histpnt->next) histcount++;

if(!(harray=(hptr *)malloc_2(histcount*sizeof(hptr)))) return(0);
nd->numhist = histcount;
nd->harray = harray;

histpnt=&(nd->head);
for(i=0;i<histcount;i++)
	{
	*harray++ = histpnt;
	histpnt = histpnt->next;
	}

return(1);
}


/* the radix GTKWave gives a newly added trace (see AddNodeTraceReturn) */
static TraceFlagsType srcview_default_flags(nptr nd)
{
int n;

if(!nd->extvals) return(TR_BIN);

switch(nd->vartype)
	{
	case ND_VCD_INTEGER:
	case ND_VCD_PARAMETER:
	case ND_SV_INT:
	case ND_SV_SHORTINT:
	case ND_SV_LONGINT:	return(TR_SIGNED|TR_RJUSTIFY);
	default:		break;
	}

n = nd->msi - nd->lsi;
if(n < 0) n = -n;
n++;

return((n > 3) ? (TR_HEX|TR_RJUSTIFY) : (TR_BIN|TR_RJUSTIFY));
}


static gboolean srcview_vec_int(nptr nd, const char *vec, guint64 *out)
{
int i, n;
guint64 v = 0;

if(!vec) return(FALSE);

n = nd->msi - nd->lsi;
if(n < 0) n = -n;
n++;
if(n > 64) return(FALSE);

for(i=0;i<n;i++)
	{
	char c = vec[i];

	if((c == AN_0) || (c == '0'))
		{
		v <<= 1;
		}
	else if((c == AN_1) || (c == '1'))
		{
		v = (v << 1) | 1;
		}
	else
		{
		return(FALSE);
		}
	}

*out = v;
return(TRUE);
}


/* name from the gtkwave::sourceValueNames dict, or NULL */
static char *srcview_enum_name(const char *full, guint64 v)
{
#if defined(HAVE_LIBTCL)
Tcl_Obj *all, *key, *names = NULL, *name = NULL;
char num[32];
char *rv = NULL;

if(!GLOBALS->interp) return(NULL);

all = Tcl_GetVar2Ex(GLOBALS->interp, "gtkwave::sourceValueNames", NULL, TCL_GLOBAL_ONLY);
if(!all) return(NULL);

key = Tcl_NewStringObj(full, -1);
Tcl_IncrRefCount(key);
if((Tcl_DictObjGet(NULL, all, key, &names) == TCL_OK) && names)
	{
	Tcl_Obj *k2;

	g_snprintf(num, sizeof(num), "%" G_GUINT64_FORMAT, v);
	k2 = Tcl_NewStringObj(num, -1);
	Tcl_IncrRefCount(k2);
	if((Tcl_DictObjGet(NULL, names, k2, &name) == TCL_OK) && name)
		{
		rv = g_strdup(Tcl_GetString(name));
		}
	Tcl_DecrRefCount(k2);
	}
Tcl_DecrRefCount(key);

return(rv);
#else
(void)full;
(void)v;
return(NULL);
#endif
}


/* tidy a value string for the source: no filter colour prefix, no padding,
   valid UTF-8, not too long */
static char *srcview_clean_value(const char *s)
{
const char *p = s;
GString *g;
char *rv;

if(!s) return(NULL);

if((*p == '?') && strchr(p+1, '?')) p = strchr(p+1, '?') + 1;
while(*p == ' ') p++;

g = g_string_new(p);
while(g->len && (g->str[g->len-1] == ' ')) g_string_truncate(g, g->len-1);
if(!g->len)
	{
	g_string_free(g, TRUE);
	return(NULL);
	}

if(g->len > SRCVIEW_MAX_VALUE)
	{
	g_string_truncate(g, SRCVIEW_MAX_VALUE - 1);
	g_string_append(g, "\342\200\246");	/* ... */
	}

rv = g_utf8_make_valid(g->str, -1);
g_string_free(g, TRUE);
return(rv);
}


/* value of node ND at time MARKER as the source shows it (g_free it) */
static char *srcview_value(const char *full, nptr nd, TimeType marker)
{
Trptr t, tdisp = NULL;
TraceEnt tmp;
hptr h;
char *str = NULL, *rv = NULL;
guint64 ival = 0;
gboolean ival_ok = FALSE;

if(nd->mv.mvlfac) return(NULL);	/* data not loaded */
if(!nd->harray && !srcview_make_harray(nd)) return(NULL);

/* a trace of the same signal on display lends its radix and filters */
for(t=GLOBALS->traces.first;t;t=t->t_next)
	{
	if(!t->vector && (t->n.nd == nd) && !(t->flags & (TR_BLANK|TR_ANALOG_BLANK_STRETCH)))
		{
		tdisp = t;
		break;
		}
	}

if(tdisp)
	{
	memcpy(&tmp, tdisp, sizeof(TraceEnt));
	}
	else
	{
	memset(&tmp, 0, sizeof(TraceEnt));
	tmp.n.nd = nd;
	tmp.flags = srcview_default_flags(nd);
	}

h = bsearch_node(nd, marker - tmp.shift);
if(!h) return(NULL);

if(!nd->extvals)
	{
	unsigned char v = h->v.h_val & AN_MSK;

	str = (char *)malloc_2(2);
	str[0] = (tmp.flags & TR_INVERT) ? AN_STR_INV[v] : AN_STR[v];
	str[1] = 0;
	if((v == AN_0) || (v == AN_1))
		{
		ival = (v == AN_1);
		ival_ok = TRUE;
		}
	}
else if(h->flags & HIST_REAL)
	{
	if(!(h->flags & HIST_STRING))
		{
#ifdef WAVE_HAS_H_DOUBLE
		str = convert_ascii_real(&tmp, &h->v.h_double);
#else
		str = convert_ascii_real(&tmp, (double *)h->v.h_vector);
#endif
		}
		else
		{
		str = convert_ascii_string((char *)h->v.h_vector);
		}
	}
else
	{
	str = convert_ascii_vec(&tmp, h->v.h_vector);
	ival_ok = srcview_vec_int(nd, h->v.h_vector, &ival);
	}

if(ival_ok) rv = srcview_enum_name(full, ival);
if(!rv && str) rv = srcview_clean_value(str);
if(str) free_2(str);

return(rv);
}


/* ------------------------------------------------------------------ */
/* source window state                                                 */
/* ------------------------------------------------------------------ */

typedef struct
{
char *ident;		/* identifier as written in the source */
char *full;		/* scope + delimiter + ident: its name in the dump */
int fac;		/* GLOBALS->facs index + 1; 0 when it is not a signal */
char *shown;		/* value on screen, NULL for none */
gboolean dirty;
} srcview_sym;

typedef struct
{
int sym;
GtkTextMark *vs, *ve;	/* the value text sits between these two */
} srcview_occ;

typedef struct
{
char *file, *scope, *note;
int line;
int *extra;
int nextra;
char *sig;		/* the signal whose driver this is (t, double-click); NULL: none */
TimeType time;		/* the marker it was traced at */
} srcview_loc;

static struct
{
GtkWidget *window, *back, *title, *note, *values, *view;
GtkTextTagTable *tags;
GtkTextTag *t_lineno, *t_keyword, *t_comment, *t_string, *t_decision, *t_hit, *t_value;
GtkTextBuffer *buf;		/* owned by the view */
GtkTextMark *hitmark;
srcview_loc cur;		/* what is shown; cur.file NULL: nothing */
GPtrArray *syms;		/* srcview_sym * */
GHashTable *sym_index;		/* ident -> index + 1 (keys owned by syms) */
GArray *occ;			/* srcview_occ */
GQueue *history;		/* srcview_loc *, newest first */
guint idle_id;
guint scroll_id;		/* pending scroll to the line (srcview_scroll_idle) */
guint follow_id;		/* pending trace at the moved marker (srcview_follow_timeout) */
void *ctx, *ctx_facs;		/* context the symbols were resolved in */
int ctx_numfacs;
} sv;


static void srcview_loc_clear(srcview_loc *l)
{
g_free(l->file);
g_free(l->scope);
g_free(l->note);
g_free(l->extra);
g_free(l->sig);
memset(l, 0, sizeof(srcview_loc));
}


static void srcview_loc_set(srcview_loc *l, const char *file, int line, const char *scope,
			    const char *note, const int *extra, int nextra,
			    const char *sig, TimeType t)
{
l->file = g_strdup(file);
l->scope = g_strdup(scope ? scope : "");
l->note = g_strdup(note ? note : "");
l->line = line;
l->sig = (sig && *sig) ? g_strdup(sig) : NULL;
l->time = t;
l->nextra = (extra && (nextra > 0)) ? nextra : 0;
l->extra = NULL;
if(l->nextra)
	{
	l->extra = g_new(int, l->nextra);
	memcpy(l->extra, extra, l->nextra * sizeof(int));
	}
}


static void srcview_syms_clear(void)
{
guint i;

if(sv.sym_index) g_hash_table_remove_all(sv.sym_index);

if(sv.syms)
	{
	for(i=0;i<sv.syms->len;i++)
		{
		srcview_sym *s = g_ptr_array_index(sv.syms, i);

		g_free(s->ident);
		g_free(s->full);
		g_free(s->shown);
		g_free(s);
		}
	g_ptr_array_set_size(sv.syms, 0);
	}

if(sv.occ) g_array_set_size(sv.occ, 0);
}


static int srcview_sym_get(const char *ident, gsize len)
{
char *id = g_strndup(ident, len);
gpointer v = g_hash_table_lookup(sv.sym_index, id);
srcview_sym *s;

if(v)
	{
	g_free(id);
	return(GPOINTER_TO_INT(v) - 1);
	}

s = g_new0(srcview_sym, 1);
s->ident = id;
if(sv.cur.scope && *sv.cur.scope)
	{
	char delim[2];

	delim[0] = GLOBALS->hier_delimeter ? GLOBALS->hier_delimeter : '.';
	delim[1] = 0;
	s->full = g_strconcat(sv.cur.scope, delim, id, NULL);
	}
	else
	{
	s->full = g_strdup(id);
	}

g_ptr_array_add(sv.syms, s);
g_hash_table_insert(sv.sym_index, s->ident, GINT_TO_POINTER(sv.syms->len));

return(sv.syms->len - 1);
}


static nptr srcview_sym_node(srcview_sym *s)
{
struct symbol *f;

if((s->fac <= 0) || !GLOBALS->facs || (s->fac > GLOBALS->numfacs)) return(NULL);
f = GLOBALS->facs[s->fac - 1];

return(f ? f->n : NULL);
}


/* ------------------------------------------------------------------ */
/* source text: SystemVerilog tokens, line numbers, value slots        */
/* ------------------------------------------------------------------ */

static const char *srcview_keyword_list[] = {
"accept_on", "alias", "always", "always_comb", "always_ff", "always_latch", "and",
"assert", "assign", "assume", "automatic", "before", "begin", "bind", "bins",
"binsof", "bit", "break", "buf", "bufif0", "bufif1", "byte", "case", "casex",
"casez", "cell", "chandle", "checker", "class", "clocking", "cmos", "config",
"const", "constraint", "context", "continue", "cover", "covergroup", "coverpoint",
"cross", "deassign", "default", "defparam", "design", "disable", "dist", "do",
"edge", "else", "end", "endcase", "endchecker", "endclass", "endclocking",
"endconfig", "endfunction", "endgenerate", "endgroup", "endinterface",
"endmodule", "endpackage", "endprimitive", "endprogram", "endproperty",
"endsequence", "endspecify", "endtable", "endtask", "enum", "event", "eventually",
"expect", "export", "extends", "extern", "final", "first_match", "for", "force",
"foreach", "forever", "fork", "forkjoin", "function", "generate", "genvar",
"global", "highz0", "highz1", "if", "iff", "ifnone", "ignore_bins",
"illegal_bins", "implements", "implies", "import", "incdir", "include",
"initial", "inout", "input", "inside", "instance", "int", "integer", "interconnect",
"interface", "intersect", "join", "join_any", "join_none", "large", "let",
"liblist", "library", "local", "localparam", "logic", "longint", "macromodule",
"matches", "medium", "modport", "module", "nand", "negedge", "nettype", "new",
"nexttime", "nmos", "nor", "noshowcancelled", "not", "notif0", "notif1", "null",
"or", "output", "package", "packed", "parameter", "pmos", "posedge", "primitive",
"priority", "program", "property", "protected", "pull0", "pull1", "pulldown",
"pullup", "pulsestyle_ondetect", "pulsestyle_onevent", "pure", "rand", "randc",
"randcase", "randsequence", "rcmos", "real", "realtime", "ref", "reg",
"reject_on", "release", "repeat", "restrict", "return", "rnmos", "rpmos",
"rtran", "rtranif0", "rtranif1", "s_always", "s_eventually", "s_nexttime",
"s_until", "s_until_with", "scalared", "sequence", "shortint", "shortreal",
"showcancelled", "signed", "small", "soft", "solve", "specify", "specparam",
"static", "string", "strong", "strong0", "strong1", "struct", "super", "supply0",
"supply1", "sync_accept_on", "sync_reject_on", "table", "tagged", "task", "this",
"throughout", "time", "timeprecision", "timeunit", "tran", "tranif0", "tranif1",
"tri", "tri0", "tri1", "triand", "trior", "trireg", "type", "typedef", "union",
"unique", "unique0", "unsigned", "until", "until_with", "untyped", "use", "uwire",
"var", "vectored", "virtual", "void", "wait", "wait_order", "wand", "weak",
"weak0", "weak1", "while", "wildcard", "wire", "with", "within", "wor", "xnor",
"xor", NULL };

static GHashTable *srcview_keywords;

static gboolean srcview_is_keyword(const char *s)
{
if(!srcview_keywords)
	{
	int i;

	srcview_keywords = g_hash_table_new(g_str_hash, g_str_equal);
	for(i=0;srcview_keyword_list[i];i++)
		{
		g_hash_table_add(srcview_keywords, (gpointer)srcview_keyword_list[i]);
		}
	}

return(g_hash_table_contains(srcview_keywords, s));
}


typedef struct { glong start, end; GtkTextTag *tag; } srcview_span;
typedef struct { int sym; glong end; } srcview_occ_at;

typedef struct
{
GString *text;
glong chars;		/* characters (not bytes) in text */
GArray *spans;		/* srcview_span */
GArray *occs;		/* srcview_occ_at */
} srcview_builder;


static void sb_add(srcview_builder *b, const char *p, gsize n)
{
gsize i;

g_string_append_len(b->text, p, n);
for(i=0;i<n;i++)
	{
	if(((unsigned char)p[i] & 0xC0) != 0x80) b->chars++;
	}
}


static void sb_span(srcview_builder *b, glong start, GtkTextTag *tag)
{
srcview_span s;

if(b->chars <= start) return;
s.start = start;
s.end = b->chars;
s.tag = tag;
g_array_append_val(b->spans, s);
}


static void sb_lineno(srcview_builder *b, int lineno)
{
char buf[32];
glong start = b->chars;

g_snprintf(buf, sizeof(buf), "%5d  ", lineno);
sb_add(b, buf, strlen(buf));
sb_span(b, start, sv.t_lineno);
}


#define SV_IDCHAR(c) (isalnum((unsigned char)(c)) || ((c) == '_') || ((c) == '$'))

static void srcview_tokenize(srcview_builder *b, const char *src)
{
const char *p = src;
int lineno = 1;
gboolean in_comment = FALSE;
char prev = 0;		/* last significant character outside comments */
glong start;

sb_lineno(b, lineno);

while(*p)
	{
	if(*p == '\n')
		{
		sb_add(b, p, 1);
		p++;
		if(*p) sb_lineno(b, ++lineno);
		continue;
		}

	/* block comments, possibly over several lines */
	if(in_comment || ((p[0] == '/') && (p[1] == '*')))
		{
		start = b->chars;
		if(!in_comment)
			{
			sb_add(b, p, 2);
			p += 2;
			in_comment = TRUE;
			}
		while(*p && (*p != '\n'))
			{
			if((p[0] == '*') && (p[1] == '/'))
				{
				sb_add(b, p, 2);
				p += 2;
				in_comment = FALSE;
				break;
				}
			sb_add(b, p, 1);
			p++;
			}
		sb_span(b, start, sv.t_comment);
		continue;
		}

	if((p[0] == '/') && (p[1] == '/'))
		{
		const char *e = strchr(p, '\n');
		gsize n = e ? (gsize)(e - p) : strlen(p);

		start = b->chars;
		sb_add(b, p, n);
		sb_span(b, start, sv.t_comment);
		p += n;
		continue;
		}

	if(*p == '"')
		{
		const char *q = p + 1;

		while(*q && (*q != '"') && (*q != '\n'))
			{
			if((*q == '\\') && q[1] && (q[1] != '\n')) q++;
			q++;
			}
		if(*q == '"') q++;

		start = b->chars;
		sb_add(b, p, q - p);
		sb_span(b, start, sv.t_string);
		p = q;
		prev = '"';
		continue;
		}

	/* numbers: 12, 4'b10x1, 'h1F, '0 */
	if(isdigit((unsigned char)*p) || ((p[0] == '\'') && p[1] && strchr("sSbBoOdDhH01xXzZ", p[1])))
		{
		const char *q = p;

		while(isdigit((unsigned char)*q) || (*q == '_')) q++;
		if(*q == '\'')
			{
			q++;
			if((*q == 's') || (*q == 'S')) q++;
			if(*q && strchr("bBoOdDhH", *q)) q++;
			while(isxdigit((unsigned char)*q) || (*q && strchr("xXzZ_?", *q))) q++;
			}

		sb_add(b, p, q - p);
		p = q;
		prev = '0';
		continue;
		}

	/* `define names and $system_tasks */
	if(((*p == '`') || (*p == '$')) && SV_IDCHAR(p[1]))
		{
		const char *q = p + 1;

		while(SV_IDCHAR(*q)) q++;
		start = b->chars;
		sb_add(b, p, q - p);
		if(*p == '`') sb_span(b, start, sv.t_keyword);
		p = q;
		prev = 'a';
		continue;
		}

	/* escaped identifiers */
	if(*p == '\\')
		{
		const char *q = p + 1;

		while(*q && !isspace((unsigned char)*q)) q++;
		sb_add(b, p, q - p);
		p = q;
		prev = 'a';
		continue;
		}

	if(isalpha((unsigned char)*p) || (*p == '_'))
		{
		const char *q = p + 1;
		char *word;

		while(SV_IDCHAR(*q)) q++;

		start = b->chars;
		sb_add(b, p, q - p);
		word = g_strndup(p, q - p);
		if(srcview_is_keyword(word))
			{
			sb_span(b, start, sv.t_keyword);
			}
		else if(prev != '.')	/* .port(...) and a.member are not signals of this scope */
			{
			srcview_occ_at o;

			o.sym = srcview_sym_get(p, q - p);
			o.end = b->chars;
			g_array_append_val(b->occs, o);
			}
		g_free(word);

		p = q;
		prev = 'a';
		continue;
		}

	if(!isspace((unsigned char)*p)) prev = *p;
	sb_add(b, p, 1);
	p++;
	}
}


static void srcview_fill(const char *src)
{
srcview_builder b;
GtkTextIter a, e;
guint i;

b.text = g_string_sized_new(strlen(src) + strlen(src) / 4 + 64);
b.chars = 0;
b.spans = g_array_new(FALSE, FALSE, sizeof(srcview_span));
b.occs = g_array_new(FALSE, FALSE, sizeof(srcview_occ_at));

srcview_tokenize(&b, src);

gtk_text_buffer_set_text(sv.buf, b.text->str, b.text->len);

for(i=0;i<b.spans->len;i++)
	{
	srcview_span *s = &g_array_index(b.spans, srcview_span, i);

	gtk_text_buffer_get_iter_at_offset(sv.buf, &a, s->start);
	gtk_text_buffer_get_iter_at_offset(sv.buf, &e, s->end);
	gtk_text_buffer_apply_tag(sv.buf, s->tag, &a, &e);
	}

for(i=0;i<b.occs->len;i++)
	{
	srcview_occ_at *oa = &g_array_index(b.occs, srcview_occ_at, i);
	srcview_occ o;

	gtk_text_buffer_get_iter_at_offset(sv.buf, &a, oa->end);
	o.sym = oa->sym;
	o.vs = gtk_text_buffer_create_mark(sv.buf, NULL, &a, TRUE);
	o.ve = gtk_text_buffer_create_mark(sv.buf, NULL, &a, FALSE);
	g_array_append_val(sv.occ, o);
	}

g_string_free(b.text, TRUE);
g_array_free(b.spans, TRUE);
g_array_free(b.occs, TRUE);
}


/* ------------------------------------------------------------------ */
/* live values                                                         */
/* ------------------------------------------------------------------ */

static void srcview_refresh(void)
{
TimeType marker;
guint i;
gboolean need_masked_import = FALSE;
char tbuf[128];

if(!sv.window || !GLOBALS) return;
marker = GLOBALS->tims.marker;

/* find the source's signals in this context (new file, reload or tab) */
if((sv.ctx != (void *)GLOBALS) || (sv.ctx_facs != (void *)GLOBALS->facs) || (sv.ctx_numfacs != GLOBALS->numfacs))
	{
	srcview_facs_hash();
	for(i=0;i<sv.syms->len;i++)
		{
		srcview_sym *s = g_ptr_array_index(sv.syms, i);
		s->fac = GPOINTER_TO_INT(g_hash_table_lookup(sv_facs, s->full));
		}
	sv.ctx = GLOBALS;
	sv.ctx_facs = GLOBALS->facs;
	sv.ctx_numfacs = GLOBALS->numfacs;
	}

/* bring in waveform data that is not loaded yet, all in one pass */
if(marker >= 0)
	{
	for(i=0;i<sv.syms->len;i++)
		{
		nptr nd = srcview_sym_node(g_ptr_array_index(sv.syms, i));

		if(nd && nd->mv.mvlfac)
			{
			if(GLOBALS->is_lx2)
				{
				lx2_set_fac_process_mask(nd);
				need_masked_import = TRUE;
				}
				else
				{
				import_trace(nd);
				}
			}
		}
	if(need_masked_import) lx2_import_masked();
	if(!sv.window) return;	/* closed while busy */
	}

for(i=0;i<sv.syms->len;i++)
	{
	srcview_sym *s = g_ptr_array_index(sv.syms, i);
	nptr nd = srcview_sym_node(s);
	char *v = (nd && (marker >= 0)) ? srcview_value(s->full, nd, marker) : NULL;

	if(g_strcmp0(v, s->shown))
		{
		g_free(s->shown);
		s->shown = v;
		s->dirty = TRUE;
		}
		else
		{
		g_free(v);
		s->dirty = FALSE;
		}
	}

for(i=0;i<sv.occ->len;i++)
	{
	srcview_occ *o = &g_array_index(sv.occ, srcview_occ, i);
	srcview_sym *s = g_ptr_array_index(sv.syms, o->sym);
	GtkTextIter a, e;

	if(!s->dirty) continue;

	gtk_text_buffer_get_iter_at_mark(sv.buf, &a, o->vs);
	gtk_text_buffer_get_iter_at_mark(sv.buf, &e, o->ve);
	gtk_text_buffer_delete(sv.buf, &a, &e);
	if(s->shown)
		{
		char *txt = g_strconcat("=", s->shown, NULL);

		gtk_text_buffer_get_iter_at_mark(sv.buf, &a, o->vs);
		gtk_text_buffer_insert_with_tags(sv.buf, &a, txt, -1, sv.t_value, NULL);
		g_free(txt);
		}
	}

for(i=0;i<sv.syms->len;i++)
	{
	((srcview_sym *)g_ptr_array_index(sv.syms, i))->dirty = FALSE;
	}

if(marker >= 0)
	{
	char *lbl;

	reformat_time(tbuf, marker + GLOBALS->global_time_offset, GLOBALS->time_dimension);
	lbl = g_strdup_printf("Values at the marker: %s", tbuf);
	gtk_label_set_text(GTK_LABEL(sv.values), lbl);
	g_free(lbl);
	}
	else
	{
	gtk_label_set_text(GTK_LABEL(sv.values), "No marker: click in the waves to see the values here.");
	}
}


static gboolean srcview_refresh_idle(gpointer data)
{
(void)data;

sv.idle_id = 0;
srcview_refresh();

return(G_SOURCE_REMOVE);
}


/* The window shows a signal's driver (t, Trace Driver, a double-click in the
   source) and the marker has moved: ask for the driver at the marker again
   (cbTraceDriverView: the script adds no signals), so the line, its
   decisions and the note stay those of the marker's time.  Once the marker
   has stopped for a moment: dragging it does not send a request per step. */
static gboolean srcview_follow_timeout(gpointer data)
{
char *sig;

(void)data;

if(!sv.window || !sv.cur.sig || (GLOBALS->tims.marker < 0) || (GLOBALS->tims.marker == sv.cur.time))
	{
	sv.follow_id = 0;
	return(G_SOURCE_REMOVE);
	}

if(GLOBALS->in_tcl_callback || GLOBALS->tcl_running)
	{
	return(G_SOURCE_CONTINUE);	/* a script is running: try again */
	}

sv.follow_id = 0;
sig = g_strdup(sv.cur.sig);
srcview_fire_trace(WAVE_TCLCB_TRACE_DRIVER_VIEW, GLOBALS->tims.marker, sig, TRUE);
g_free(sig);

return(G_SOURCE_REMOVE);
}


static void srcview_follow_schedule(void)
{
if(!sv.window || !sv.cur.sig || (GLOBALS->tims.marker < 0) || (GLOBALS->tims.marker == sv.cur.time)) return;

if(sv.follow_id) g_source_remove(sv.follow_id);
sv.follow_id = g_timeout_add(250, srcview_follow_timeout, NULL);
}


void srcview_marker_changed(void)
{
if(sv.window && !sv.idle_id)
	{
	sv.idle_id = g_idle_add_full(G_PRIORITY_LOW, srcview_refresh_idle, NULL, NULL);
	}
srcview_follow_schedule();
}


/* ------------------------------------------------------------------ */
/* the window                                                          */
/* ------------------------------------------------------------------ */

static gboolean srcview_show_loc(const char *file, int line, const char *scope, const char *note,
				 const int *extra, int nextra, gboolean remember,
				 const char *sig, TimeType sigtime);

static void srcview_back(void)
{
srcview_loc *l;

if(!sv.history || g_queue_is_empty(sv.history)) return;

l = g_queue_pop_head(sv.history);
srcview_show_loc(l->file, l->line, l->scope, l->note, l->extra, l->nextra, FALSE, l->sig, l->time);
srcview_loc_clear(l);
g_free(l);
srcview_follow_schedule();	/* traced at another time: trace it at the marker */
}


static void srcview_back_clicked(GtkWidget *w, gpointer data)
{
(void)w;
(void)data;

srcview_back();
}


static gboolean srcview_window_key(GtkWidget *w, GdkEventKey *event, gpointer data)
{
(void)w;
(void)data;

if(event->keyval == GDK_KEY_Escape)
	{
	gtk_widget_destroy(sv.window);
	return(TRUE);
	}

if((event->keyval == GDK_KEY_BackSpace) || ((event->keyval == GDK_KEY_Left) && (event->state & GDK_MOD1_MASK)))
	{
	srcview_back();
	return(TRUE);
	}

return(FALSE);
}


/* double-click on a signal in the source: trace its driver */
static gboolean srcview_view_click(GtkWidget *w, GdkEventButton *event, gpointer data)
{
GtkTextIter it;
gint bx, by, off;
guint i;

(void)w;
(void)data;

if((event->type != GDK_2BUTTON_PRESS) || (event->button != 1)) return(FALSE);
if(event->window != gtk_text_view_get_window(GTK_TEXT_VIEW(sv.view), GTK_TEXT_WINDOW_TEXT)) return(FALSE);

gtk_text_view_window_to_buffer_coords(GTK_TEXT_VIEW(sv.view), GTK_TEXT_WINDOW_TEXT,
	(gint)event->x, (gint)event->y, &bx, &by);
if(!gtk_text_view_get_iter_at_location(GTK_TEXT_VIEW(sv.view), &it, bx, by)) return(FALSE);
off = gtk_text_iter_get_offset(&it);

for(i=0;i<sv.occ->len;i++)
	{
	srcview_occ *o = &g_array_index(sv.occ, srcview_occ, i);
	srcview_sym *s = g_ptr_array_index(sv.syms, o->sym);
	GtkTextIter e;
	gint eo;

	gtk_text_buffer_get_iter_at_mark(sv.buf, &e, o->vs);
	eo = gtk_text_iter_get_offset(&e);
	if((off < eo) && (off >= eo - (gint)strlen(s->ident)))
		{
		/* the text view's own multi-click handling has selected a word
		   by now (at the second press): drop that selection */
		gtk_text_buffer_place_cursor(sv.buf, &it);

		if(!s->fac)
			{
			char *msg = g_strdup_printf("%s is not a signal in the dump.\n", s->full);
			srcview_message(msg);
			g_free(msg);
			return(TRUE);
			}

		srcview_fire_trace(WAVE_TCLCB_TRACE_DRIVER, GLOBALS->tims.marker, s->full, FALSE);
		return(TRUE);
		}
	}

return(FALSE);
}


static void srcview_destroyed(GtkWidget *w, gpointer data)
{
(void)w;
(void)data;

if(sv.idle_id)
	{
	g_source_remove(sv.idle_id);
	sv.idle_id = 0;
	}
if(sv.scroll_id)
	{
	g_source_remove(sv.scroll_id);
	sv.scroll_id = 0;
	}
if(sv.follow_id)
	{
	g_source_remove(sv.follow_id);
	sv.follow_id = 0;
	}

srcview_syms_clear();
g_ptr_array_free(sv.syms, TRUE);
g_hash_table_destroy(sv.sym_index);
g_array_free(sv.occ, TRUE);
sv.syms = NULL;
sv.sym_index = NULL;
sv.occ = NULL;

srcview_loc_clear(&sv.cur);
while(sv.history && !g_queue_is_empty(sv.history))
	{
	srcview_loc *l = g_queue_pop_head(sv.history);
	srcview_loc_clear(l);
	g_free(l);
	}

sv.window = sv.back = sv.title = sv.note = sv.values = sv.view = NULL;
sv.buf = NULL;
sv.hitmark = NULL;
sv.ctx = sv.ctx_facs = NULL;
}


static GtkTextTag *srcview_new_tag(const char *first_prop, ...)
{
GtkTextTag *tag = gtk_text_tag_new(NULL);
va_list ap;

va_start(ap, first_prop);
g_object_set_valist(G_OBJECT(tag), first_prop, ap);
va_end(ap);

gtk_text_tag_table_add(sv.tags, tag);
g_object_unref(tag);	/* the table keeps it */

return(tag);
}


static void srcview_window(void)
{
GtkWidget *vbox, *hbox, *sw, *hint;

if(sv.window) return;

if(!sv.tags)
	{
	sv.tags = gtk_text_tag_table_new();
	sv.t_lineno   = srcview_new_tag("foreground", "#8c8c8c", NULL);
	sv.t_keyword  = srcview_new_tag("foreground", "#8b1a9a", "weight", PANGO_WEIGHT_BOLD, NULL);
	sv.t_comment  = srcview_new_tag("foreground", "#3f7f3f", "style", PANGO_STYLE_ITALIC, NULL);
	sv.t_string   = srcview_new_tag("foreground", "#a35200", NULL);
	sv.t_decision = srcview_new_tag("paragraph-background", "#dbe9ff", NULL);
	sv.t_hit      = srcview_new_tag("paragraph-background", "#fff1a6", NULL);
	sv.t_value    = srcview_new_tag("foreground", "#0a3d91", "background", "#e3ecfb",
					"weight", PANGO_WEIGHT_BOLD, "scale", 0.9, NULL);
	}

sv.syms = g_ptr_array_new();
sv.sym_index = g_hash_table_new(g_str_hash, g_str_equal);
sv.occ = g_array_new(FALSE, FALSE, sizeof(srcview_occ));
if(!sv.history) sv.history = g_queue_new();

sv.window = gtk_window_new(GTK_WINDOW_TOPLEVEL);
gtk_window_set_title(GTK_WINDOW(sv.window), "GTKWave source");
gtk_window_set_default_size(GTK_WINDOW(sv.window), 920, 640);
g_signal_connect(sv.window, "destroy", G_CALLBACK(srcview_destroyed), NULL);
g_signal_connect(sv.window, "key-press-event", G_CALLBACK(srcview_window_key), NULL);

vbox = gtk_box_new(GTK_ORIENTATION_VERTICAL, 4);
gtk_container_set_border_width(GTK_CONTAINER(vbox), 6);
gtk_container_add(GTK_CONTAINER(sv.window), vbox);

hbox = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
sv.back = gtk_button_new_with_label("Back");
gtk_widget_set_tooltip_text(sv.back, "Previous source location (Backspace)");
g_signal_connect(sv.back, "clicked", G_CALLBACK(srcview_back_clicked), NULL);
gtk_box_pack_start(GTK_BOX(hbox), sv.back, FALSE, FALSE, 0);

sv.title = gtk_label_new("");
gtk_label_set_xalign(GTK_LABEL(sv.title), 0.0);
gtk_label_set_selectable(GTK_LABEL(sv.title), TRUE);
gtk_label_set_ellipsize(GTK_LABEL(sv.title), PANGO_ELLIPSIZE_START);
gtk_box_pack_start(GTK_BOX(hbox), sv.title, TRUE, TRUE, 0);
gtk_box_pack_start(GTK_BOX(vbox), hbox, FALSE, FALSE, 0);

sv.note = gtk_label_new("");
gtk_label_set_xalign(GTK_LABEL(sv.note), 0.0);
gtk_label_set_line_wrap(GTK_LABEL(sv.note), TRUE);
gtk_label_set_selectable(GTK_LABEL(sv.note), TRUE);
gtk_box_pack_start(GTK_BOX(vbox), sv.note, FALSE, FALSE, 0);

sv.values = gtk_label_new("");
gtk_label_set_xalign(GTK_LABEL(sv.values), 0.0);
gtk_box_pack_start(GTK_BOX(vbox), sv.values, FALSE, FALSE, 0);

sw = gtk_scrolled_window_new(NULL, NULL);
gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(sw), GTK_POLICY_AUTOMATIC, GTK_POLICY_AUTOMATIC);
gtk_scrolled_window_set_shadow_type(GTK_SCROLLED_WINDOW(sw), GTK_SHADOW_IN);

sv.buf = gtk_text_buffer_new(sv.tags);
sv.view = gtk_text_view_new_with_buffer(sv.buf);
g_object_unref(sv.buf);	/* the view keeps it */
gtk_text_view_set_editable(GTK_TEXT_VIEW(sv.view), FALSE);
gtk_text_view_set_cursor_visible(GTK_TEXT_VIEW(sv.view), FALSE);
gtk_text_view_set_monospace(GTK_TEXT_VIEW(sv.view), TRUE);
gtk_text_view_set_left_margin(GTK_TEXT_VIEW(sv.view), 4);
g_signal_connect(sv.view, "button-press-event", G_CALLBACK(srcview_view_click), NULL);
gtk_container_add(GTK_CONTAINER(sw), sv.view);
gtk_box_pack_start(GTK_BOX(vbox), sw, TRUE, TRUE, 0);

hint = gtk_label_new("Values and the traced driver follow the marker.  Double-click a signal: its driver.  Backspace: back.  Esc: close.");
gtk_label_set_ellipsize(GTK_LABEL(hint), PANGO_ELLIPSIZE_END);	/* never widens the window */
gtk_label_set_xalign(GTK_LABEL(hint), 0.0);
gtk_widget_set_sensitive(hint, FALSE);
gtk_box_pack_start(GTK_BOX(vbox), hint, FALSE, FALSE, 0);

gtk_widget_show_all(sv.window);
}


/* new file: fresh buffer, tokens, value slots */
static void srcview_load(char *contents)
{
GtkTextBuffer *nb;
GtkTextIter start;
char *d, *text;
const char *s;

for(s=d=contents;*s;s++)		/* CRLF -> LF */
	{
	if(*s != '\r') *d++ = *s;
	}
*d = 0;
text = g_utf8_make_valid(contents, -1);

srcview_syms_clear();
nb = gtk_text_buffer_new(sv.tags);
gtk_text_view_set_buffer(GTK_TEXT_VIEW(sv.view), nb);
g_object_unref(nb);
sv.buf = nb;

srcview_fill(text);
g_free(text);

gtk_text_buffer_get_start_iter(sv.buf, &start);
sv.hitmark = gtk_text_buffer_create_mark(sv.buf, NULL, &start, TRUE);
sv.ctx = NULL;			/* resolve the new names */
}


static void srcview_tag_line(GtkTextTag *tag, int ln)
{
GtkTextIter a, e;

gtk_text_buffer_get_iter_at_line(sv.buf, &a, ln - 1);
e = a;
if(!gtk_text_iter_ends_line(&e)) gtk_text_iter_forward_to_line_end(&e);
gtk_text_buffer_apply_tag(sv.buf, tag, &a, &e);
}


/* A new window has no size and no line heights yet when it is filled: the
   line is then at y=0 and the scroll lands at the top. This idle runs after
   GTK has sized the window and validated the text, and scrolls again. */
static gboolean srcview_scroll_idle(gpointer data)
{
(void)data;

sv.scroll_id = 0;
if(sv.window && sv.view && sv.hitmark)
	{
	gtk_text_view_scroll_to_mark(GTK_TEXT_VIEW(sv.view), sv.hitmark, 0.0, TRUE, 0.0, 0.35);
	}

return(G_SOURCE_REMOVE);
}


static void srcview_mark_lines(void)
{
GtkTextIter a, e;
int i, nlines = gtk_text_buffer_get_line_count(sv.buf);

gtk_text_buffer_get_bounds(sv.buf, &a, &e);
gtk_text_buffer_remove_tag(sv.buf, sv.t_hit, &a, &e);
gtk_text_buffer_remove_tag(sv.buf, sv.t_decision, &a, &e);

for(i=0;i<sv.cur.nextra;i++)
	{
	int ln = sv.cur.extra[i];

	if((ln >= 1) && (ln <= nlines) && (ln != sv.cur.line)) srcview_tag_line(sv.t_decision, ln);
	}

if((sv.cur.line >= 1) && (sv.cur.line <= nlines))
	{
	srcview_tag_line(sv.t_hit, sv.cur.line);
	gtk_text_buffer_get_iter_at_line(sv.buf, &a, sv.cur.line - 1);
	gtk_text_buffer_move_mark(sv.buf, sv.hitmark, &a);
	gtk_text_view_scroll_to_mark(GTK_TEXT_VIEW(sv.view), sv.hitmark, 0.0, TRUE, 0.0, 0.35);
	if(!sv.scroll_id) sv.scroll_id = g_idle_add_full(G_PRIORITY_LOW, srcview_scroll_idle, NULL, NULL);
	}
}


static void srcview_update_header(void)
{
char *base = g_path_get_basename(sv.cur.file);
char *title, *wtitle;

if(sv.cur.scope && *sv.cur.scope)
	{
	title = g_strdup_printf("%s:%d    in %s", base, sv.cur.line, sv.cur.scope);
	}
	else
	{
	title = g_strdup_printf("%s:%d", base, sv.cur.line);
	}
wtitle = g_strdup_printf("GTKWave source: %s", base);

gtk_label_set_text(GTK_LABEL(sv.title), title);
gtk_widget_set_tooltip_text(sv.title, sv.cur.file);
gtk_window_set_title(GTK_WINDOW(sv.window), wtitle);
gtk_label_set_text(GTK_LABEL(sv.note), sv.cur.note ? sv.cur.note : "");
gtk_widget_set_visible(sv.note, sv.cur.note && *sv.cur.note);
gtk_widget_set_sensitive(sv.back, sv.history && !g_queue_is_empty(sv.history));

g_free(base);
g_free(title);
g_free(wtitle);
}


static gboolean srcview_show_loc(const char *file, int line, const char *scope, const char *note,
				 const int *extra, int nextra, gboolean remember,
				 const char *sig, TimeType sigtime)
{
gboolean same;
char *contents = NULL;
GError *err = NULL;

if(!GLOBALS || !file || !*file) return(FALSE);
if(!scope) scope = "";

same = sv.window && sv.cur.file && !strcmp(sv.cur.file, file) && !g_strcmp0(sv.cur.scope, scope);
if(!same && !g_file_get_contents(file, &contents, NULL, &err))
	{
	char *msg = g_strdup_printf("Source view: cannot read %s: %s\n", file, err ? err->message : "error");

	srcview_message(msg);
	g_free(msg);
	if(err) g_error_free(err);
	return(FALSE);
	}

srcview_window();

if(remember && sv.cur.file && !(same && (sv.cur.line == line)))
	{
	srcview_loc *l = g_new0(srcview_loc, 1);

	srcview_loc_set(l, sv.cur.file, sv.cur.line, sv.cur.scope, sv.cur.note, sv.cur.extra, sv.cur.nextra,
			sv.cur.sig, sv.cur.time);
	g_queue_push_head(sv.history, l);
	while(g_queue_get_length(sv.history) > SRCVIEW_MAX_HISTORY)
		{
		srcview_loc *old = g_queue_pop_tail(sv.history);
		srcview_loc_clear(old);
		g_free(old);
		}
	}

srcview_loc_clear(&sv.cur);
srcview_loc_set(&sv.cur, file, line, scope, note, extra, nextra, sig, sigtime);

if(!same)
	{
	srcview_load(contents);
	g_free(contents);
	}

srcview_update_header();
srcview_mark_lines();
srcview_refresh();
gtk_window_present(GTK_WINDOW(sv.window));

return(TRUE);
}


gboolean srcview_show(const char *file, int line, const char *scope, const char *note,
		      const int *extra, int nextra)
{
return(srcview_show_loc(file, line, scope, note, extra, nextra, TRUE, NULL, -1));
}


#if defined(HAVE_LIBTCL)
int gtkwavetcl_showSource(ClientData clientData, Tcl_Interp *interp, int objc, Tcl_Obj *const objv[])
{
const char *file, *scope = "", *note = "";
int line = 0, nextra = 0, i, nelems = 0;
int *extra = NULL;
Tcl_Obj **elems = NULL;
gboolean ok;

(void)clientData;

if((objc < 3) || (objc > 6))
	{
	Tcl_WrongNumArgs(interp, 1, objv, "file line ?scope? ?note? ?lines?");
	return(TCL_ERROR);
	}

file = Tcl_GetString(objv[1]);
if(Tcl_GetIntFromObj(interp, objv[2], &line) != TCL_OK) return(TCL_ERROR);
if(objc > 3) scope = Tcl_GetString(objv[3]);
if(objc > 4) note = Tcl_GetString(objv[4]);
if(objc > 5)
	{
	if(Tcl_ListObjGetElements(interp, objv[5], &nelems, &elems) != TCL_OK) return(TCL_ERROR);
	extra = g_new0(int, nelems + 1);
	for(i=0;i<nelems;i++)
		{
		if(Tcl_GetIntFromObj(NULL, elems[i], &extra[nextra]) == TCL_OK) nextra++;
		}
	}

/* in answer to a trace request: the window follows that signal's driver
   (a follow request's answer stays out of the Back history); otherwise
   (Driver, Load) it shows a fixed place */
ok = srcview_show_loc(file, line, scope, note, extra, nextra, !sv_tracing_view,
		      sv_tracing_sig, sv_tracing_sig ? sv_tracing_time : -1);
g_free(extra);

if(!ok)
	{
	Tcl_SetObjResult(interp, Tcl_ObjPrintf("cannot show %s", file));
	return(TCL_ERROR);
	}

Tcl_SetObjResult(interp, Tcl_NewIntObj(line));
return(TCL_OK);
}


/* gtkwave::showStatus TEXT: a message in the status area under the signals */
int gtkwavetcl_showStatus(ClientData clientData, Tcl_Interp *interp, int objc, Tcl_Obj *const objv[])
{
char *msg;

(void)clientData;

if(objc != 2)
	{
	Tcl_WrongNumArgs(interp, 1, objv, "text");
	return(TCL_ERROR);
	}

msg = g_strdup_printf("%s\n", Tcl_GetString(objv[1]));
/* the classic interface's status area; in the toolbar interface status_text
   only writes to stderr, and the script prints its messages itself */
if(GLOBALS->text_status_c_2) status_text(msg);
srcview_status_label(msg);
g_free(msg);

return(TCL_OK);
}
#endif
