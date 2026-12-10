'use strict'
const schema={
 '--max-model-len':{label:'Total context tokens',min:4096,max:131072,integer:true},
 '--max-num-seqs':{label:'Concurrent sequences',min:1,max:96,integer:true},
 '--max-num-batched-tokens':{label:'Batched tokens',min:512,max:32768,integer:true},
 '--gpu-memory-utilization':{label:'GPU memory fraction',min:.1,max:.95},
 '--kv-cache-memory-bytes':{label:'KV cache bytes (blank = automatic)',min:1073741824,max:103079215104,integer:true,optional:true},
 '--kv-cache-dtype':{label:'KV cache dtype',choices:['auto','fp8']},
 '--cpu-offload-gb':{label:'CPU weight offload GiB',min:0,max:128,integer:true},
 '--enable-prefix-caching':{label:'Prefix caching',boolean:true}
};
function validateParameters(input){if(!input||typeof input!=='object'||Array.isArray(input))throw Error('Parameters must be an object.');const out={};for(const [key,value]of Object.entries(input)){const rule=schema[key];if(!rule)throw Error('Unsupported launch parameter: '+key);if(rule.optional&&(value===''||value===null)){out[key]=null;continue}if(rule.boolean){if(typeof value!=='boolean')throw Error('Expected boolean: '+key)}else if(rule.choices){if(!rule.choices.includes(value))throw Error('Invalid value: '+key)}else if(typeof value!=='number'||!Number.isFinite(value)||value<rule.min||value>rule.max||(rule.integer&&!Number.isInteger(value)))throw Error('Out-of-range value: '+key);out[key]=value}return out}
module.exports={schema,validateParameters}
