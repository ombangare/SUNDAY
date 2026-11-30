import { spawn, type ChildProcessWithoutNullStreams } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { createInterface } from "node:readline";
import { app } from "electron";
import type { IntegrationHub } from "./integration";
import { isMicState, validateAgentEvent, type MicState } from "../src/shared/ipc";

export class BackendBridge {
  private proc: ChildProcessWithoutNullStreams | null = null;
  private unsubscribe: (() => void) | null = null;
  private shuttingDown = false;
  micState: MicState = "starting";
  micDetail = "Starting the voice assistant…";
  constructor(private hub: IntegrationHub) {}

  private updateMic(state: MicState, detail: string) {
    this.micState = state;
    this.micDetail = detail;
    this.hub.panel.pushMessage({ role: "system", text: detail });
    this.hub.controller.setSpeech(detail);
  }

  start() {
    if (process.env.SUNDAY_NO_BACKEND === "1") {
      this.micState = "muted";
      this.micDetail = "Voice is disabled for this session.";
      return;
    }
    const root = path.join(app.getAppPath(), "backend");
    const python = process.env.SUNDAY_PYTHON || path.join(root, ".venv", "Scripts", "python.exe");
    if (!existsSync(python)) {
      this.updateMic("error", "Voice assistant could not start. Run scripts/setup.ps1 and restart SUNDAY.");
      return;
    }
    this.proc = spawn(python, ["-u", "-m", "sunday_agent"], {cwd:root, windowsHide:true, env:{...process.env,PYTHONUTF8:"1",SUNDAY_DATA_DIR:process.env.SUNDAY_DATA_DIR || path.join(app.getPath("userData"),"backend-v1")}});
    const child=this.proc;
    child.stdin.on("error", () => {});
    createInterface({input:child.stdout}).on("line", line => {
      if(line.length>64000) return;
      try {
        const msg=JSON.parse(line);
        if(msg.type==="ready" && !this.unsubscribe) this.unsubscribe=this.hub.panel.onUserMessage(text => this.send({type:"command",text}));
        if(msg.type==="event") { const event=validateAgentEvent(msg.event); if(event) this.hub.dispatchAgentEvent(event); }
        if(msg.type==="clear") this.hub.controller.clearSpeech();
        if(msg.type==="message" && typeof msg.text==="string") {
          if(msg.role==="system" && isMicState(msg.micState)) this.updateMic(msg.micState,msg.text);
          else if(msg.role==="sunday" || msg.role==="system") this.hub.panel.pushMessage({role:msg.role,text:msg.text});
          if(msg.role==="user") this.hub.recordVoiceMessage(msg.text);
        }
      } catch { /* non-protocol output is not rendered */ }
    });
    child.stderr.on("data", data=>console.error("[backend]",String(data).slice(0,1000)));
    const disconnect = (detail: string) => {
      if (this.proc !== child) return;
      this.unsubscribe?.();
      this.unsubscribe = null;
      this.proc = null;
      this.hub.controller.setState("idle");
      if (!this.shuttingDown) this.updateMic("error", detail);
    };
    child.once("exit", (code) => disconnect(`The voice assistant stopped (exit ${code ?? "unknown"}). Check the launch terminal, then restart SUNDAY.`));
    child.once("error", (err) => disconnect(`Could not start the voice assistant. ${err.message}`));
  }
  send(value:Record<string,unknown>) { if(this.proc?.stdin.writable) this.proc.stdin.write(JSON.stringify(value)+"\n"); }
  stop() { this.shuttingDown = true; const p=this.proc; this.send({type:"shutdown"}); if(p) setTimeout(()=>{if(p.exitCode===null) p.kill();},2500).unref(); }
}
