package br.unifor.ppgia.resilience4j.circuitBreaker;

import io.github.resilience4j.circuitbreaker.CircuitBreakerConfig;
import io.github.resilience4j.circuitbreaker.CircuitBreakerConfig.SlidingWindowType;

public class CircuitBreakerRequestModel {
    private final Float failureRateThreshold;
    private final Integer slidingWindowSize;
    private final Integer minimumNumberOfCalls;
    private final Integer waitDurationInOpenState; // [ms]
    private final Integer permittedNumberOfCallsInHalfOpenState;
    private final Integer slowCallRateThreshold;
    private final Integer slowCallDurationThreshold; //[ms]
    // COUNT_BASED (library default) or TIME_BASED. With TIME_BASED, slidingWindowSize is in seconds.
    private final SlidingWindowType slidingWindowType;

    public CircuitBreakerRequestModel(Float failureRateThreshold,
                                      Integer slidingWindowSize,
                                      Integer minimumNumberOfCalls,
                                      Integer waitDurationInOpenState,
                                      Integer permittedNumberOfCallsInHalfOpenState,
                                      Integer slowCallRateThreshold,
                                      Integer slowCallDurationThreshold,
                                      String slidingWindowType
    ) {
        this.failureRateThreshold = failureRateThreshold;
        this.slidingWindowSize = slidingWindowSize;
        this.minimumNumberOfCalls = minimumNumberOfCalls;
        this.waitDurationInOpenState = waitDurationInOpenState;
        this.permittedNumberOfCallsInHalfOpenState = permittedNumberOfCallsInHalfOpenState;
        this.slowCallRateThreshold = slowCallRateThreshold;
        this.slowCallDurationThreshold = slowCallDurationThreshold;
        this.slidingWindowType = slidingWindowType == null || slidingWindowType.isEmpty()
                ? CircuitBreakerConfig.DEFAULT_SLIDING_WINDOW_TYPE
                : SlidingWindowType.valueOf(slidingWindowType);
    }

    public Float getFailureRateThreshold() {
        return failureRateThreshold;
    }

    public Integer getSlidingWindowSize() {
        return slidingWindowSize;
    }

    public Integer getMinimumNumberOfCalls() {
        return minimumNumberOfCalls;
    }

    public Integer getWaitDurationInOpenState() {
        return waitDurationInOpenState;
    }

    public Integer getPermittedNumberOfCallsInHalfOpenState() {
        return permittedNumberOfCallsInHalfOpenState;
    }

    public Integer getSlowCallRateThreshold() {
        return slowCallRateThreshold;
    }

    public Integer getSlowCallDurationThreshold() {
        return slowCallDurationThreshold;
    }

    public SlidingWindowType getSlidingWindowType() {
        return slidingWindowType;
    }
}
