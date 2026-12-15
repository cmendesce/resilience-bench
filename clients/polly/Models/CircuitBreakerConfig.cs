namespace ResiliencePatterns.Polly.Models
{
    public class CircuitBreakerConfig
    {
        // DurationOfBreak is the original experiment's name; DurationOfBreaking is kept for older configs.
        public int DurationOfBreak { get; set; }
        public int DurationOfBreaking { get; set; }
        public int ExceptionsAllowedBeforeBreaking { get; set; }
        public bool IsSimpleConfiguration { get; set; }
        public double FailureThreshold { get; set; }
        public double SamplingDuration { get; set; }
        public int MinimumThroughput { get; set; }
    }
}
