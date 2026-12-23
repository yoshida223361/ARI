// Optional local test driver. JSON lines over stdin/stdout, no network listener.
import {createInterface} from "node:readline";
import {performance} from "node:perf_hooks";
import {getLlama, LlamaChatSession} from "node-llama-cpp";

const [modelPath, backend = "vulkan"] = process.argv.slice(2);
const ll = await getLlama({build:"never", gpu:backend === "cpu" ? false : backend});
const model = await ll.loadModel({modelPath});
const context = await model.createContext({contextSize:4096, threads:4});
const seq = context.getSequence();
const vote = await ll.createGrammar({grammar:'root ::= "Y" | "N"'});
const plan = await ll.createGrammar({grammar:'root ::= "S" | "D" | "C"'});
const reply = value => process.stdout.write(JSON.stringify(value) + "\n");
reply({ready:true,backend:ll.gpu || "cpu"});
for await (const line of createInterface({input:process.stdin, crlfDelay:Infinity})) {
    const {prompt, mode, schema, seed, temperature} = JSON.parse(line);
    const started = performance.now(), cpu = process.cpuUsage();
    const before = seq.tokenMeter.getState();
    await seq.clearHistory();
    const session = new LlamaChatSession({contextSequence:seq,autoDisposeSequence:false});
    try {
        const grammar = schema ? await ll.createGrammarForJsonSchema(schema) :
            (mode === "plan" ? plan : vote);
        const result = await session.prompt(prompt, {
            temperature, seed, grammar, maxTokens:schema ? 512 : 1,
            signal:AbortSignal.timeout(90000)
        });
        const spent = process.cpuUsage(cpu);
        const {usedInputTokens,usedOutputTokens} = seq.tokenMeter.diff(before);
        reply({text:result,ms:Math.round((performance.now()-started)*100)/100,
            cpu_ms:(spent.user + spent.system)/1000,rss_mib:Math.round(process.memoryUsage().rss/1048576),
            input_tokens:usedInputTokens,output_tokens:usedOutputTokens});
    } catch (error) {
        reply({error:error.name,ms:Math.round(performance.now()-started)});
    } finally {
        session.dispose({disposeSequence:false});
    }
}
await context.dispose();
await model.dispose();
await ll.dispose();
