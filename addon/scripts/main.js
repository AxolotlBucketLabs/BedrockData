import {
  BlockPermutation,
  BlockStates,
  BlockTypes,
  EntityTypes,
  ItemStack,
  ItemTypes,
  system,
  world,
} from "@minecraft/server";

const chunkSize = 2048;

console.warn("BedrockData collector script loaded.");

function collectBlockStates() {
  return BlockStates.getAll().map((state) => ({
    id: state.id,
    validValues: state.validValues,
  }));
}

function collectBlockTypes() {
  return BlockTypes.getAll().map((type) => {
    try {
      return {
        id: type.id,
        defaultStates: BlockPermutation.resolve(type.id).getAllStates(),
      };
    } catch (error) {
      return {
        id: type.id,
        defaultStates: null,
        error: String(error),
      };
    }
  });
}

function collectItemTypes() {
  return ItemTypes.getAll().map((type) => {
    const stack = new ItemStack(type, 1);
    return {
      id: type.id,
      tags: stack.getTags(),
      componentTypes: stack.getComponents().map((component) => component.typeId),
      isStackable: stack.isStackable,
      maxAmount: stack.maxAmount,
    };
  });
}

function collectEntityTypes() {
  return EntityTypes.getAll().map((type) => ({ id: type.id }));
}

function sendData() {
  try {
    console.warn("BedrockData collector is reading the game registries.");
    const payload = {
      blockStates: collectBlockStates(),
      blockTypes: collectBlockTypes(),
      itemTypes: collectItemTypes(),
      entityTypes: collectEntityTypes(),
    };
    console.warn(
      `BedrockData collector found ${payload.blockStates.length} block states, ${payload.blockTypes.length} block types, ${payload.itemTypes.length} item types, and ${payload.entityTypes.length} entity types.`,
    );
    const serialized = JSON.stringify(payload);
    const chunks = [];
    let chunk = "";
    for (const character of serialized) {
      chunk += character;
      if (chunk.length >= chunkSize) {
        chunks.push(chunk);
        chunk = "";
      }
    }
    if (chunk.length > 0) {
      chunks.push(chunk);
    }
    for (let index = 0; index < chunks.length; index++) {
      console.warn(`BEDROCKDATA_CHUNK ${index + 1}/${chunks.length}:${chunks[index]}`);
    }
    console.warn(`BEDROCKDATA_COMPLETE ${chunks.length}`);
  } catch (error) {
    console.error(`BEDROCKDATA_ERROR ${String(error)}`);
  }
}

world.afterEvents.worldLoad.subscribe(() => {
  console.warn("BedrockData collector received the worldLoad event.");
  system.runTimeout(sendData, 20);
});
