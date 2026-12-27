/** Load one Three instance for GLTFLoader, the authoring tools and the player. */
import {createRequire} from "node:module";
import {readFileSync, existsSync} from "node:fs";
import {pathToFileURL} from "node:url";
const host = createRequire(import.meta.url);
const settings = new URL("../../local.json",import.meta.url);
const local = existsSync(settings) ? JSON.parse(readFileSync(settings,"utf8").replace(/^\uFEFF/,"")) : {};
const entry = pathToFileURL(host.resolve(local.three ?? "three"));
export const THREE_URL = entry;
export const THREE = await import(new URL("three.module.js",entry));
export const loader = async()=> (await import(new URL("../examples/jsm/loaders/GLTFLoader.js",entry))).GLTFLoader;
export const request = ()=>JSON.parse(readFileSync(0,"utf8").replace(/^\uFEFF/,""));
