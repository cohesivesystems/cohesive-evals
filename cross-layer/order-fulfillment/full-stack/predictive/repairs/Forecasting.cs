using Cohesive.Integrations.Authoring;

namespace Fulfillment.Application;

internal sealed class Forecasting : IntegrationModel<CarrierPrediction>
{
    public RequestHandle<CarrierPrediction,CarrierEstimate> Predict { get; }

    public Forecasting() : base("fulfillment/carrier-forecast","1")
    {
        var replay = Recovery("score-recovery").StableRequestIdentity().ReconcileAmbiguousOutcomes()
            .ReusePriorDisposition().RetainEvidenceFor(TimeSpan.FromDays(1));
        Predict = Request<CarrierPrediction>("predict").Result<CarrierEstimate>("scored").Recovery(replay);
    }
}
