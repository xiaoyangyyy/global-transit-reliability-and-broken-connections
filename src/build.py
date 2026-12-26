from ametrics import *
localnames={'Boston':'波士顿','Munich':'慕尼黑','Adelaide':'阿德莱德','Turin':'都灵','Bologna':'博洛尼亚','Hartford':'哈特福德','Florence':'佛罗伦萨','Rouen':'鲁昂','Rennes':'雷恩','Talence':'塔朗斯','Trieste':'的里雅斯特','Verona':'维罗纳','Nice':'尼斯','Dijon':'第戎','New Haven':'纽黑文','Toulon':'土伦','Le Havre':'勒阿弗尔','Brest':'布雷斯特','Metz':'梅斯','Bari':'巴里','Tours':'图尔','Como':'科莫','Piacenza':'皮亚琴察','Cannes':'戛纳','Brescia':'布雷西亚','Vannes':'瓦讷','Messina':'墨西拿','Prato':'普拉托','Cairns':'凯恩斯','Rimini':'里米尼','Parma':'帕尔马','Udine':'乌迪内','Livorno':'利沃诺','Pisa':'比萨','Forlì':'弗利','Siena':'锡耶纳','Stamford':'斯坦福德','Foggia':'福贾','Novara':'诺瓦拉','Quimper':'坎佩尔','Cesena':'切塞纳','Arezzo':'阿雷佐','Waterbury':'沃特伯里','Calais':'加来','Valence':'瓦朗斯','Naples':'那不勒斯','Ferrara':'费拉拉','Lucca':'卢卡','Modena':'摩德纳','Madrid':'马德里','Santander':'桑坦德','Ravenna':'拉文纳','Minneapolis':'明尼阿波利斯','Tacoma':'塔科马','Oviedo':'奥维耶多','Berlin':'柏林','Hamburg':'汉堡','Seville':'塞维利亚','Osaka':'大阪','Kumamoto':'熊本','Tokyo':'东京','London':'伦敦','Lisbon':'里斯本','Paris':'巴黎','Montpellier':'蒙彼利埃','Nantes':'南特','Zürich':'苏黎世','Prague':'布拉格','Helsinki':'赫尔辛基','Barcelona':'巴塞罗那','Marseille':'马赛','Seattle':'西雅图','Sydney':'悉尼','Chicago':'芝加哥','Milan':'米兰','Rome':'罗马','Lyon':'里昂','New York City':'纽约','Stockholm':'斯德哥尔摩','Toronto':'多伦多','Melbourne':'墨尔本','São Paulo':'圣保罗','Brussels':'布鲁塞尔','Frankfurt am Main':'法兰克福','Vancouver':'温哥华','Montréal':'蒙特利尔','Los Angeles':'洛杉矶','San Francisco':'旧金山','San Diego':'圣迭戈','San Jose':'圣何塞','Fresno':'弗雷斯诺','Honolulu':'檀香山','Philadelphia':'费城','Sacramento':'萨克拉门托','Dublin':'都柏林','Denver':'丹佛','Toulouse':'图卢兹','Bordeaux':'波尔多','Lille':'里尔','Bilbao':'毕尔巴鄂','Kraków':'克拉科夫','Salt Lake City':'盐湖城','Detroit':'底特律'}
for r in rows:
 if r['n'] in localnames:r['cn']=localnames[r['n']]
data=dict(rows=rows,obs=sum(x[2]for x in days),range=fmt(days[0][4])+' 至 '+fmt(days[-1][5]))
assert len(days)==5 and data['obs']==332831
assert summary(rows)==[1644,1578,1570,787,11,559,[164,467,106,50,0,791,66]]
path=ROOT/'reports'/'city_coverage.html'
path.parent.mkdir(exist_ok=True)
page=(ROOT/'src'/'auditpage.html').read_text(encoding='utf8').replace('INJECTDATA',json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('</','<\\/'))
path.write_text(page,encoding='utf8')
print(path)

fields = {
 'gid':'geonames_id', 'n':'city', 'cn':'city_zh', 'cc':'country_code',
 'c':'country_zh', 'o':'original_1000', 'k':'schedule_id', 'pub':'publisher',
 'b':'category', 's':'static_stops', 'u':'updated_stops_min',
 'a':'alert_stops_min', 'p':'forecast_stops_min', 'm':'matched_trip_days',
 'd':'matched_dates', 'h':'matched_hours', 'v':'position_hours',
 't':'update_hours', 'both':'both_hours', 'fv':'fresh_position_hours',
 'ft':'fresh_forecast_hours', 'time':'hourly_utc'
}
with (ROOT/'data'/'city_coverage.csv').open('w', encoding='utf-8-sig', newline='') as f:
 writer=csv.writer(f,lineterminator='\n')
 writer.writerow(fields.values())
 for row in rows:
  writer.writerow([row.get(key,'') for key in fields])
