let
    Source = PostgreSQL.Database(ServerName, DatabaseName, [CreateNavigationProperties=false]),
    FactEvent = Source{[Schema="threatlens_bi", Item="fact_event"]}[Data],
    Typed = Table.TransformColumnTypes(FactEvent, {{"occurred_date", type date}, {"risk", Int64.Type}})
in
    Typed
