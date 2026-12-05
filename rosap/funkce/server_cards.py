"""Admin-only server view, driven by validated YAML card order."""
from html import escape

def h(value):
    return escape(str(value), quote=True)

def table(peers, identity, options):
    d = identity.data or {} if identity else {}
    with peers.lock:
        inventory = list(peers.peers)
    columns = [('Server', None), ('IP', 'show_ip'), ('Síť', 'show_network_type'), ('HTTP stav', 'show_status'), ('Odezva', 'show_latency'), ('Výměna ROSAP', 'show_rosap_status')]
    selected = [i for i, (_, key) in enumerate(columns) if key is None or options.get(key, True)]
    def row(values):
        return '<tr>'+''.join('<td>'+values[i]+'</td>' for i in selected)+'</tr>'
    rows = row([h(d.get('location_name') or 'Místní server')+' · místní','—','—','Místní','—','—'])
    for p in inventory:
        prefix = h(p['prefix'])
        rows += row([h(p['nazev']),h(p['adresa']),h(p['sit']),f'<span data-peer-result="{prefix}">Čeká na měření</span>',f'<span data-peer-latency="{prefix}">—</span>','Neaktivní'])
    head = ''.join('<th>'+columns[i][0]+'</th>' for i in selected)
    stamp = '<p id="peer-stamp">Načítání měření…</p>' if options.get('show_last_check', True) else ''
    return '<div id="peer-live"><div class="rosap-table-scroll"><table class="rosap-server-table"><thead><tr>'+head+'</tr></thead><tbody>'+rows+'</tbody></table></div>'+stamp+'<button type="button" data-peer="measure">Změřit nyní</button><p id="peer-status" role="status"></p><small>HTTP dostupnost z této instalace, nikoli stav VPN trasy.</small></div>'

def render_servers(data, peers, identity, local, renderer, device="desktop"):
    result=[]
    cols=data['layout']['columns']
    for card in renderer.ordered('rosap.view.lokality_a_servery.cards', [c for c in data['cards'] if c['type']!='local_details' and c.get('visible',True)], device):
        if not card.get('visible',True): continue
        kind=card['type']; title=h(card['title'])
        if kind=='server_table': body=table(peers,identity,card.get('options',{}))
        elif kind=='server_controls':
            body=peers.controls().replace('<details class="rosap-local-server"><summary>+ Přidat server / spravovat evidenci</summary>','<div>',1).removesuffix('</details>')+'</div>'
        elif kind=='local_details':
            body=(identity.render() if identity else '')+local.render()
            # Flatten the existing read-only sections; card controls outer collapse.
            import re
            body=re.sub(r'<details(?: class="[^"]*")?>\s*<summary>(.*?)</summary>',r'<section><h4>\1</h4>',body).replace('</details>','</section>')
        else:
            result.append(renderer.render_configured_card(card, data))
            continue
        result.append(renderer.render_configured_card(card, data, device=device, body=body))
    return f'<section class="rosap-view" data-view="lokality_a_servery"><h2>{h(data["title"])}</h2><div class="rosap-grid rosap-server-grid" style="--columns:{cols};--spacing:{data["layout"]["spacing"]}px">'+''.join(result)+'</div></section>'
