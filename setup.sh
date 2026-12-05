#!/bin/bash

# leve-agentic-framework Setup Script

set -e

REPO_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
MODEL_DIR="$HOME/models"
MODEL_MAP_FILE="$HOME/.pi/agent/model-map.json"

function usage() {
    echo "Usage: $0 [--global | --project]"
    echo "  --global: Install skills and templates to your user home directory (available everywhere)."
    echo "  --project: Install skills and context to the CURRENT directory (makes this project autonomous)."
    exit 1
}

function map_models() {
    echo "🔍 Scanning for models in $MODEL_DIR..."
    if [ ! -d "$MODEL_DIR" ]; then
        echo "  ❌ Error: Models directory $MODEL_DIR not found."
        return
    fi

    # Get list of .gguf files
    models=($(ls "$MODEL_DIR"/*.gguf 2>/dev/null))

    if [ ${#models[@]} -eq 0 ]; then
        echo "  ⚠️  No .gguf models found in $MODEL_DIR. Skipping model mapping."
        return
    fi

    echo "  Found ${#models[@]} models:"
    for i in "${!models[@]}"; do
        echo "    [$i] $(basename "${models[$i]}")"
    done

    echo ""
    echo "--- Model Mapping Configuration ---"
    echo "Which model should be used for DEEP THINKING (Architect/Planner)?"
    echo "Enter the index number (e.g., 0):"
    read deep_idx
    deep_model=$(basename "${models[$deep_idx]}")

    echo ""
    echo "Which model should be used for LIGHTWEIGHT tasks (Coder/Worker)?"
    echo "Enter the index number (e.g., 1):"
    read light_idx
    light_model=$(basename "${models[$light_idx]}")

    # Create JSON mapping
    echo "{\"deep\": \"$deep_model\", \"lightweight\": \"$light_model\"}" > "$MODEL_MAP_FILE"
    echo "  ✅ Model mapping saved to $MODEL_MAP_FILE"
}

if [ $# -eq 0 ]; then
    usage
fi

MODE=$1

if [ "$MODE" == "--global" ]; then
    echo "🚀 Installing leve-agentic-framework GLOBALLY..."
    
    SKILLS_DIR="$HOME/.agents/skills"
    PROMPTS_DIR="$HOME/.pi/agent/prompts"

    mkdir -p "$SKILLS_DIR"
    mkdir -p "$PROMPTS_DIR"

    # Link Skills
    for skill_dir in "$REPO_DIR/skills/"*; do
        if [ -d "$skill_dir" ]; then
            skill_name=$(basename "$skill_dir")
            ln -sf "$skill_dir" "$SKILLS_DIR/$skill_name"
            echo "  ✅ Linked skill: $skill_name"
        fi
    done

    # Link Templates
    for template_file in "$REPO_DIR/templates/"*.md; do
        if [ -f "$template_file" ]; then
            template_name=$(basename "$template_file")
            ln -sf "$template_file" "$PROMPTS_DIR/$template_name"
            echo "  ✅ Linked template: $template_name"
        fi
    done

    # Map Models
    map_models

    echo "🎉 Global installation complete!"

elif [ "$MODE" == "--project" ]; then
    echo "🚀 Bootstrapping THIS project for Autonomy..."
    
    TARGET_DIR=".agents"
    mkdir -p "$TARGET_DIR/skills"
    mkdir -p "$TARGET_DIR/templates"

    # Copy Skills
    cp -r "$REPO_DIR/skills/"* "$TARGET_DIR/skills/"
    echo "  ✅ Copied skills to $TARGET_DIR/skills/"

    # Copy Context (The Magic Part)
    cp "$REPO_DIR/project-context.md" "$TARGET_DIR/context.md"
    echo "  ✅ Added autonomy context to $TARGET_DIR/context.md"

    # Copy Templates
    cp "$REPO_DIR/templates/"*.md "$TARGET_DIR/templates/"
    echo "  ✅ Copied templates to $TARGET_DIR/templates/"

    echo "🎉 Project is now leve-agentic-framework ready!"
    echo "💡 Just start Pi in this directory and give it a goal."

else
    usage
fi
