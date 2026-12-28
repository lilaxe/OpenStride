"""Tracks drawn in the Map tab: way between the points, altitudes, figures, GPX files, saved tracks.

A track is a list of points placed by the athlete and, between two of them, a leg:
{"by": "path" | "line" | "file", "track": [[lat, lng, altitude | None]], "ways": see app.tracks.routing | None}.
- path: follows the paths of OpenStreetMap (app.tracks.routing); `rough`: drawn while the usual service was busy.
- line: straight line, off the paths.
- file: part of an imported file, kept as it is.
"""
