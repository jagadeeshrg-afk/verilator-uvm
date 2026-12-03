/*
 * Debug navigation for GTKWave: single-key zoom and driver tracing, Driver /
 * Load actions on the signal popup menu, and a source window that shows the
 * values of the source's signals at the primary marker.
 *
 * This program is free software; you can redistribute it and/or
 * modify it under the terms of the GNU General Public License
 * as published by the Free Software Foundation; either version 2
 * of the License, or (at your option) any later version.
 */

#ifndef WAVE_SRCVIEW_H
#define WAVE_SRCVIEW_H

#include <config.h>
#include <gtk/gtk.h>

/* z, Z, f and t in the main window; TRUE when the key was used */
gboolean srcview_keypress(GdkEventKey *event);

/* t: trace the driver of the first highlighted signal at the marker */
void srcview_trace_selected(void);

/* signal popup menu items (GTKWave menu callback convention) */
void srcview_menu_drivers(gpointer null_data, guint callback_action, GtkWidget *widget);
void srcview_menu_loads(gpointer null_data, guint callback_action, GtkWidget *widget);
void srcview_menu_trace(gpointer null_data, guint callback_action, GtkWidget *widget);

/* the primary marker moved: refresh the source window's values */
void srcview_marker_changed(void);

/* show FILE at LINE; SCOPE is the instance whose signals the source's names
   mean (for the live values); EXTRA lines are marked as decisions.
   FALSE when FILE cannot be read. */
gboolean srcview_show(const char *file, int line, const char *scope, const char *note,
		      const int *extra, int nextra);

#if defined(HAVE_LIBTCL)
#include <tcl.h>
/* gtkwave::showSource FILE LINE ?SCOPE? ?NOTE? ?LINES? */
int gtkwavetcl_showSource(ClientData clientData, Tcl_Interp *interp, int objc, Tcl_Obj *const objv[]);
/* gtkwave::showStatus TEXT: a message in the status area */
int gtkwavetcl_showStatus(ClientData clientData, Tcl_Interp *interp, int objc, Tcl_Obj *const objv[]);
#endif

#endif
