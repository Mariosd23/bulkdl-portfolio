const { spawn } = require("node:child_process");
const path = require("node:path");

const python = process.env.BULKDL_PYTHON || (process.platform === "win32" ? "python" : "python3");
const host = process.env.BULKDL_HOST || "127.0.0.1";
const port = process.env.BULKDL_PORT || "2323";
const args = ["-m", "uvicorn", "dashboard.main:app", "--host", host, "--port", port, ...process.argv.slice(2)];
const child = spawn(python, args, { cwd: path.resolve(__dirname, ".."), stdio: "inherit" });
for (const signal of ["SIGINT", "SIGTERM"]) process.on(signal, () => child.kill(signal));
child.on("error", (error) => { console.error(error); process.exitCode = 1; });
child.on("exit", (code, signal) => { process.exitCode = code ?? (signal ? 1 : 0); });
