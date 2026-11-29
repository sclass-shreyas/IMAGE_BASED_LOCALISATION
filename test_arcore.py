"""Standalone AR Teleop UDP diagnostic; backend uses the same receiver module."""
import argparse
import time

from src.arcore_receiver import ArcoreMotionAdapter, ArcoreUdpReceiver, AdapterSettings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=5005)
    parser.add_argument("--heading-deg", type=float, default=0.0)
    parser.add_argument("--forward-axis", choices=("+X", "-X", "+Y", "-Y", "+Z", "-Z"), default="-Y")
    parser.add_argument("--right-axis", choices=("+X", "-X", "+Y", "-Y", "+Z", "-Z"), default="-X")
    args = parser.parse_args()
    adapter = ArcoreMotionAdapter(args.heading_deg,
                                  AdapterSettings(forward_axis=args.forward_axis,
                                                  right_axis=args.right_axis))
    receiver = ArcoreUdpReceiver(args.port).start()
    print(f"Listening for AR Teleop UDP on 0.0.0.0:{args.port}; Ctrl+C to quit")
    print("Axis mapping is provisional: verify forward/back and turn signs before use.")
    try:
        while True:
            event = receiver.receive(0.5)
            if event is None:
                print(f"\r{receiver.status()['status']} · waiting for phone packets       ", end="", flush=True)
                continue
            if event["packet"] is None:
                print(f"\nRejected packet: {event['error']}")
                continue
            packet = event["packet"]
            motion, status = adapter.process(packet, time.monotonic())
            if motion:
                print("\n" + f"status={motion['status']} forward={motion['forward_delta_m']:+.3f} m "
                      f"right={motion['right_delta_m']:+.3f} m yaw={motion['yaw_delta_rad']:+.3f} rad "
                      f"speed={status.get('implied_speed_mps', 0):.2f} m/s")
            else:
                print(f"\r{status['status']} · ts={packet['ts']} · rx={receiver.status()['packet_rate_hz']} Hz       ",
                      end="", flush=True)
    except KeyboardInterrupt:
        print("\nStopping receiver")
    finally:
        receiver.close()


if __name__ == "__main__":
    main()
