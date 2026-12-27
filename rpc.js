const MODE_ENUM = ['queue', 'steer', 'interrupt'];
const obj = (properties, required) => ({ type: 'object', properties, required, additionalProperties: false });
const sessionProp = { type: 'string', minLength: 1 };

const stateOutput = obj(
  {
    mode: { type: 'string', enum: MODE_ENUM },
    explicit: { type: 'boolean' },
  },
  ['mode', 'explicit'],
);

export const rpcDefinition = {
  id: 'interrupt',
  methods: {
    getMode: {
      input: obj({ sessionID: sessionProp }, ['sessionID']),
      output: stateOutput,
    },
    setMode: {
      input: obj(
        { sessionID: sessionProp, mode: { type: 'string', enum: MODE_ENUM } },
        ['sessionID', 'mode'],
      ),
      output: stateOutput,
    },
  },
  events: {},
};
