"""Stable layout identifiers for non-YAML panels."""
OVERVIEW=[('summary','Informace o serveru'),('resources','Úložiště a disky'),('statistics','Vytížení a statistiky'),('backups','Zálohy'),('startup','Historie a diagnostika místního serveru'),('more','Další funkce')]
MAIL=[('web','Spojení s ROSAP Web'),('readiness','Kontrola připravenosti místního HA'),('import','Import poštovních účtů'),('local','Místní poštovní účty – export')]
APP_TABS=[('apps','Aplikace'),('mail','Poštovní účty')]
APP_PANELS=[('identity','Identita místního serveru'),('cards','Aplikace a projekty'),('private','Soukromá úložiště aplikací a integrací')]
def ordered(layout,group,items,device):
    return layout.resolve(group,list(items),device) if layout else list(items)
def render_order(layout,group,items,device):
    return ''.join(items[k] for k in ordered(layout,group,items,device))

WORKSPACE_PANELS=[('info','Základní informace'),('versions','Verze a instalace'),('sources','Zdrojové kódy a checkpointy'),('docs','Dokumentace a historie'),('database','Databáze a datová úložiště'),('history','Historie přenosů a aktualizací'),('more','Další funkce')]
DISTRIBUTION_LEFT=[('data_sources','Datové zdroje'),('current','API připojení'),('locations','App / Projekt / Lokality'),('diagnostics','Diagnostika spojení'),('more','Další funkce')]
DISTRIBUTION_RIGHT=[('sync','Oprávnění souborových přenosů'),('packages','Distribuční balíčky'),('history','Historie přenosů'),('more','Další funkce')]
