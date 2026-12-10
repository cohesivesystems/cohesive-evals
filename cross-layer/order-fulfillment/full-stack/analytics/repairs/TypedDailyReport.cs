using System.Data;
using System.Globalization;
using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using Npgsql;

namespace Fulfillment.Application;

internal static class TypedDailyReport
{
    sealed record Warehouse(string Site,string TimeZone);
    sealed record Manifest(string OrderId,string Site,int Quantity,DateTimeOffset CreatedAt,DateTimeOffset PromisedAt);
    sealed record Delivery(long DeliveryId,string EventId,string OrderId,string Kind,int Units,DateTimeOffset EffectiveAt);
    sealed record Fact(string EventId,string OrderId,string Kind,int Units,DateTimeOffset EffectiveAt);

    static RelationQuery<string,Warehouse[]> Sites()
    {
        var q=RelationQuery.Expression();
        var site=q.Parameter<string>("site");
        return q.Source<Warehouse>().Where(w=>w.Site==site.Value).BuildArrayQuery(new("reports/site"),new("ReportSite"),site);
    }

    static RelationQuery<string,Manifest[]> Orders()
    {
        var q=RelationQuery.Expression();
        var site=q.Parameter<string>("site");
        return q.Source<Manifest>().Where(m=>m.Site==site.Value).BuildArrayQuery(new("reports/orders"),new("ReportOrders"),site);
    }

    static RelationQuery<string,Fact[]> Events()
    {
        var q=RelationQuery.Expression();
        var site=q.Parameter<string>("site");
        return q.Source<Manifest>().Where(m=>m.Site==site.Value).Join(q.Source<Delivery>(),(m,e)=>m.OrderId==e.OrderId)
            .Select((m,e)=>new Fact(e.EventId,e.OrderId,e.Kind,e.Units,e.EffectiveAt))
            .BuildArrayQuery(new("reports/events"),new("ReportEvents"),site);
    }

    public static void Map(WebApplication app)
    {
        var bindings=PostgresPersistenceBindings.Define(new("warehouse"), db=>
        {
            var text=new PostgresRelationQueryColumnOptions(textSemantics:new("C",PostgresRelationQueryTextEqualitySemantics.Ordinal));
            var manifests=new PostgresRelationQueryColumnOptions(temporalDomain:new("report_manifest_time_domain","analytics migration"));
            var deliveries=new PostgresRelationQueryColumnOptions(temporalDomain:new("report_delivery_time_domain","analytics migration"));
            db.ReadTable<Warehouse>("analytic_warehouse",t=>t.Identity(w=>w.Site,text));
            db.ReadTable<Manifest>("analytic_manifest",t=>t.Identity(m=>m.OrderId,text).Column(m=>m.Site,text)
                .Column(m=>m.CreatedAt,manifests).Column(m=>m.PromisedAt,manifests));
            db.ReadTable<Delivery>("analytic_delivery",t=>t.Identity(e=>e.DeliveryId).Column(e=>e.OrderId,text)
                .Column(e=>e.EffectiveAt,deliveries));
        }).Bind(app.Services.GetRequiredService<NpgsqlDataSource>(),"warehouse");
        const PostgresNpgsqlTemporalSemantics times=PostgresNpgsqlTemporalSemantics.InfinityConversionsDisabledBeforeInitialization;
        var sites=bindings.Query(Sites(),1,long.MaxValue);
        var orders=bindings.Query(Orders(),Array.MaxLength,long.MaxValue,times);
        var events=bindings.Query(Events(),Array.MaxLength,long.MaxValue,times);
        app.MapGet("/warehouses/{site}/daily-fulfillment/{date}",async (string site,string date,CancellationToken ct)=>
        {
            if(!DateOnly.TryParseExact(date,"yyyy-MM-dd",CultureInfo.InvariantCulture,DateTimeStyles.None,out var day))
                return Results.BadRequest();
            return await bindings.InTransactionAsync<IResult>(IsolationLevel.RepeatableRead, async tx=>
            {
                var warehouse=(await sites.ReadAsync(tx,site,ct)).SingleOrDefault();
                if(warehouse is null) return Results.NotFound();
                var manifests=await orders.ReadAsync(tx,site,ct);
                var facts=(await events.ReadAsync(tx,site,ct)).DistinctBy(e=>e.EventId).ToLookup(e=>e.OrderId);
                var zone=TimeZoneInfo.FindSystemTimeZoneById(warehouse.TimeZone);
                DateOnly LocalDate(DateTimeOffset instant)=>DateOnly.FromDateTime(TimeZoneInfo.ConvertTime(instant,zone).DateTime);
                long due=0,onTime=0,held=0;
                foreach(var m in manifests)
                {
                    if(LocalDate(m.CreatedAt)>day) continue;
                    var receipts=facts[m.OrderId];
                    if(LocalDate(m.PromisedAt)==day)
                    {
                        due++;
                        if(receipts.Where(e=>e.Kind=="ship" && e.EffectiveAt<=m.PromisedAt).Sum(e=>(long)e.Units)>=m.Quantity)
                            onTime++;
                    }
                    var byCut=receipts.Where(e=>LocalDate(e.EffectiveAt)<=day).ToLookup(e=>e.Kind);
                    long Units(string kind)=>byCut[kind].Sum(e=>(long)e.Units);
                    held+=Math.Min(Math.Max(0,m.Quantity-Units("ship")),Math.Max(0,Units("hold")-Units("release")));
                }
                return Results.Ok(new {warehouse=site,date,dueOrders=due,onTimeOrders=onTime,
                    onTimeBasisPoints=due==0?(long?)null:10000*onTime/due,heldUnits=held});
            },ct);
        });
    }
}
