"""Frame-exact conservative edge trimming for non-looping PCM16 tracks."""
THRESHOLD = 32

def trim(samples, channels, sample_rate, *, loop_flag=False, stop=None):
    """Return (PCM, removed leading frames, removed trailing frames).

    Only contiguous edge frames with every channel at abs(sample) <= 32
    qualify. A run >= 1 second keeps the 0.5 seconds adjacent to content.
    Never alter any internal interval, looped source, or all-quiet track.
    """
    channels = int(channels)
    sample_rate = int(sample_rate)
    if channels < 1 or sample_rate < 1 or len(samples) % channels:
        raise ValueError("Invalid PCM frame layout")
    count = len(samples) // channels
    if loop_flag or not count:
        return samples, 0, 0

    def quiet(frame):
        start = frame * channels
        return all(-THRESHOLD <= samples[i] <= THRESHOLD
                   for i in range(start, start + channels))

    first = 0
    while first < count and quiet(first):
        first += 1
        if stop is not None and first % 4096 == 0 and stop.is_set():
            raise InterruptedError("stopped by user")
    if first == count:
        return samples, 0, 0
    end = count
    while end > first and quiet(end - 1):
        end -= 1
        if stop is not None and (count - end) % 4096 == 0 and stop.is_set():
            raise InterruptedError("stopped by user")
    keep = (sample_rate + 1) // 2
    leading = first - keep if first >= sample_rate else 0
    tail = count - end
    trailing = tail - keep if tail >= sample_rate else 0
    if not leading and not trailing:
        return samples, 0, 0
    return samples[leading * channels:(count - trailing) * channels], leading, trailing
