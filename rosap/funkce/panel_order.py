"""Stable layout identifiers for non-YAML panels."""
OVERVIEW=[('summary','Informace o serveru'),('resources','Úložiště a disky'),('statistics','Vytížení a statistiky'),('backups','Zálohy'),('startup','Historie a diagnostika místního serveru'),('database','Databáze ROSAP HA'),('more','Další funkce')]
MAIL=[('web','Spojení s ROSAP Web'),('readiness','Kontrola připravenosti místního HA'),('import','Import poštovních účtů'),('local','Místní poštovní účty – export')]
APP_TABS=[('apps','Aplikace'),('mail','Poštovní účty')]
APP_PANELS=[('identity','Identita místního serveru'),('cards','Aplikace a projekty'),('private','Soukromá úložiště aplikací a integrací')]
def ordered(layout,group,items,device):
    return layout.resolve(group,list(items),device) if layout else list(items)
def render_order(layout,group,items,device):
    return ''.join(items[k] for k in ordered(layout,group,items,device))
