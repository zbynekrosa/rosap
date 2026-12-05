"""Stable layout identifiers for non-YAML panels."""
OVERVIEW=[('identity','Identita místního serveru'),('local_details','Údaje místního serveru'),('summary','Místní server'),('resources','Vytížení a disky místního HA'),('backups','Zálohy Home Assistantu'),('startup','Kontrola prostředí a první spuštění')]
MAIL=[('web','Spojení s ROSAP Web'),('readiness','Kontrola připravenosti místního HA'),('import','Import poštovních účtů'),('local','Místní poštovní účty – export')]
APP_TABS=[('apps','Aplikace'),('mail','Poštovní účty')]
APP_PANELS=[('identity','Identita místního serveru'),('cards','Aplikace a projekty'),('private','Soukromá úložiště aplikací a integrací')]
def ordered(layout,group,items,device):
    return layout.resolve(group,list(items),device) if layout else list(items)
def render_order(layout,group,items,device):
    return ''.join(items[k] for k in ordered(layout,group,items,device))
