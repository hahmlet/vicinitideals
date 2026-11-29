"""Factory pages (Factory-Sim, DECISIONS O-pages): the factory's own area of the site.

Factory-Sim (the factory simulation) publishes what it works out -- a plan's
buying list today, the running costs later -- and the site keeps the choices
Steph makes on top of it. Its data lives in the ``factory`` Postgres schema,
clear of the financial model (``app/engines``) and of FLATS screening
(``flats.*``); nothing here reads or writes either.

Modules: ``materials`` (the Materials view's calculation, a port of the old
page's script), ``store`` (the database documents), ``access`` (who may edit).
"""
