import argparse
import json
import sys
import time
from pathlib import Path
from tv_agent.agent import VisionAgent
from tv_agent.controllers import ACTIONS, ADBController, DemoController
from tv_agent.flow import Flow, flow_from_run, replay, scripted_run, start_app, check_playback

def main():
    p = argparse.ArgumentParser(description='Local Ollama-powered TV automation')
    p.add_argument('--device', choices=['demo', 'adb'], default='demo')
    p.add_argument('--serial', help='ADB device serial or IP:port')
    p.add_argument('--model', default='qwen3-vl:4b')
    p.add_argument('--ollama-host', default='http://localhost:11434')
    p.add_argument('--goal', default='Navigate to the Search screen and verify that the search input is visible.')
    p.add_argument('--max-steps', type=int, default=15)
    p.add_argument('--delay', type=float, default=1.0)
    p.add_argument('--output', default='runs')
    p.add_argument('--screenshot-only', action='store_true', help='Capture screenshot without calling model')
    p.add_argument('--launch', metavar='PACKAGE', help='App package to open before the run, e.g. com.example.tvapp')
    p.add_argument('--launch-wait', type=float, default=5.0, help='Seconds to wait for the launched app to load')
    g = p.add_argument_group('record / replay')
    g.add_argument('--record', metavar='NAME', help='Let the model find the path (needs --launch), then save it to flows/NAME')
    g.add_argument('--actions', metavar='KEYS', help='With --record: press this comma-separated key list instead of asking '
                   'the model to explore, e.g. BACK,LEFT,LEFT,OK (screenshots and playback check still recorded)')
    g.add_argument('--replay',metavar='FLOW_DIR', help='Replay a recorded flow without the model')
    g.add_argument('--heal', action='store_true', help='On replay, let the model take over if the screen no longer matches')
    g.add_argument('--no-playback-check', action='store_true', help='Skip media-session / frame-diff playback verification')
    g.add_argument('--no-model-verify', action='store_true',
                   help='Playback check uses frame change only (no model question); cannot tell guide-with-video from full-screen playback')
    g.add_argument('--flows-dir', default='flows')
    args = p.parse_args()
    controller = DemoController() if args.device == 'demo' else ADBController(args.serial)

    if args.replay:
        flow_dir = Path(args.replay)
        flow = Flow.load(flow_dir)
        flow_dir = flow_dir if flow_dir.is_dir() else flow_dir.parent
        if args.no_playback_check:
            flow.verify_playback = False
        agent = VisionAgent(controller, model=args.model, host=args.ollama_host, delay=args.delay, output_dir=args.output)
        heal = (lambda: agent.run(flow.goal, args.max_steps)) if args.heal else None
        verifier = None if args.no_model_verify else agent.check
        report = replay(flow, flow_dir, controller, Path(args.output), heal=heal, verifier=verifier)
        print(json.dumps({'status': report['status'], 'report': f"{report['run_dir']}/report.json", 'error': report['error']}, indent=2))
        return 0 if report['status'] == 'PASS' else 1

    if args.record:
        if not args.launch:
            p.error('--record needs --launch PACKAGE so every replay starts the same way')
        try:
            start_app(controller, args.launch, args.launch_wait)
        except Exception as exc:
            print(f'Launch failed: {exc}', file=sys.stderr)
            return 2
        agent = VisionAgent(controller, model=args.model, host=args.ollama_host, delay=args.delay, output_dir=args.output)
        if args.actions:
            actions = [a.strip().upper() for a in args.actions.split(',') if a.strip()]
            bad = [a for a in actions if a not in ACTIONS]
            if bad:
                p.error(f'unknown actions {bad}; allowed: {",".join(ACTIONS)}')
            result = scripted_run(controller, actions, Path(args.output), args.delay)
        else:
            result = agent.run(args.goal, args.max_steps)
        out = {'status': result['status'], 'report': f"{result['run_dir']}/report.json", 'error': result['error']}
        if result['status'] == 'PASS':
            if not args.no_playback_check:
                pb = check_playback(controller, args.launch, 3, question=Flow.playback_question,
                                    verifier=None if args.no_model_verify else agent.check)
                out['playback'] = {k: v for k, v in pb.items() if k != 'frames'}
                if not pb['playing']:
                    out['status'] = 'FAIL'
                    out['error'] = 'Model said DONE but playback was not detected; flow not saved'
                    print(json.dumps(out, indent=2))
                    return 1
            flow_dir = Path(args.flows_dir) / args.record
            flow_from_run(args.record, args.launch, args.goal, result, flow_dir, launch_wait=args.launch_wait,
                          step_wait=args.delay, model=args.model, verify_playback=not args.no_playback_check)
            out['flow'] = str(flow_dir)
        print(json.dumps(out, indent=2))
        return 0 if out['status'] == 'PASS' else 1

    if args.launch:
        try:
            controller.launch(args.launch)
        except Exception as exc:
            print(f'Launch failed: {exc}', file=sys.stderr)
            return 2
        print(f'Launched {args.launch}; waiting {args.launch_wait:g}s for it to load', flush=True)
        time.sleep(args.launch_wait)
    if args.screenshot_only:
        path = Path('screenshot.png')
        path.write_bytes(controller.screenshot())
        print(f'Saved {path.resolve()}')
        return 0
    agent = VisionAgent(controller, model=args.model, host=args.ollama_host, delay=args.delay, output_dir=args.output)
    result = agent.run(args.goal, args.max_steps)
    print(json.dumps({'status': result['status'], 'report': f"{result['run_dir']}/report.json", 'error': result['error']}, indent=2))
    return 0 if result['status'] == 'PASS' else 1

if __name__ == '__main__':
    sys.exit(main())
