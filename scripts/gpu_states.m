// The share of time the graphics card spends in each of its clock states, several times a second.
//
//   clang -fobjc-arc -framework Foundation -lIOReport -o gpu_states scripts/gpu_states.m
//   ./gpu_states SECONDS [INTERVAL_MS] > states.log
//
// One line per interval: epoch milliseconds, then NAME:share for every state above 2 %. OFF is idle; of P1, P2, ... the highest
// number is the fastest clock. Reads the counters that powermetrics reads, without sudo, through the system's IOReport library.
// That library has no public header, so its few functions are declared here. macOS only.
#import <Foundation/Foundation.h>

typedef struct IOReportSubscriptionRef *Subscription;
extern CFDictionaryRef IOReportCopyChannelsInGroup(CFStringRef, CFStringRef, uint64_t, uint64_t, uint64_t) CF_RETURNS_RETAINED;
extern Subscription IOReportCreateSubscription(void *, CFMutableDictionaryRef, CFMutableDictionaryRef *, uint64_t, CFTypeRef);
extern CFDictionaryRef IOReportCreateSamples(Subscription, CFMutableDictionaryRef, CFTypeRef) CF_RETURNS_RETAINED;
extern CFDictionaryRef IOReportCreateSamplesDelta(CFDictionaryRef, CFDictionaryRef, CFTypeRef) CF_RETURNS_RETAINED;
extern int IOReportStateGetCount(CFDictionaryRef);
extern CFStringRef IOReportStateGetNameForIndex(CFDictionaryRef, int);
extern int64_t IOReportStateGetResidency(CFDictionaryRef, int);
extern CFStringRef IOReportChannelGetChannelName(CFDictionaryRef);

int main(int argc, char **argv) {
    const double seconds = argc > 1 ? atof(argv[1]) : 10;
    const int interval = argc > 2 ? atoi(argv[2]) : 250;
    CFDictionaryRef found = IOReportCopyChannelsInGroup(CFSTR("GPU Stats"), CFSTR("GPU Performance States"), 0, 0, 0);
    if (!found || interval < 20) {
        fprintf(stderr, "This Mac does not report the clock states of its graphics card\n");
        return 1;
    }
    CFMutableDictionaryRef channels = CFDictionaryCreateMutableCopy(NULL, 0, found), subscribed = NULL;
    Subscription subscription = IOReportCreateSubscription(NULL, channels, &subscribed, 0, NULL);
    CFDictionaryRef last = IOReportCreateSamples(subscription, subscribed, NULL);
    NSDate *start = [NSDate date];
    while (-start.timeIntervalSinceNow < seconds) {
        usleep(1000 * interval);
        @autoreleasepool {
            CFDictionaryRef now = IOReportCreateSamples(subscription, subscribed, NULL);
            CFDictionaryRef spent = IOReportCreateSamplesDelta(last, now, NULL);
            CFRelease(last);
            last = now;
            for (NSDictionary *row in ((__bridge NSDictionary *)spent)[@"IOReportChannels"]) {
                CFDictionaryRef channel = (__bridge CFDictionaryRef)row;
                if (![(__bridge NSString *)IOReportChannelGetChannelName(channel) isEqual:@"GPUPH"]) continue;
                const int states = IOReportStateGetCount(channel);
                double sum = 0;
                for (int i = 0; i < states; i++) sum += IOReportStateGetResidency(channel, i);
                printf("%.3f", [NSDate date].timeIntervalSince1970 * 1000);
                for (int i = 0; i < states; i++) {
                    const double share = sum > 0 ? IOReportStateGetResidency(channel, i) / sum : 0;
                    if (share > .02) printf(" %s:%.2f", [(__bridge NSString *)IOReportStateGetNameForIndex(channel, i) UTF8String], share);
                }
                printf("\n");
                fflush(stdout);
            }
            CFRelease(spent);
        }
    }
    return 0;
}
