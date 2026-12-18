"""
Indoor Map Generator
Input:
    Teaching-walk records

Output:
    Node-edge graph data
    Generated visual indoor map
    Shortest-path navigation
    Route-aware obstacle detection
    Piper voice guidance
"""

import json
import subprocess
import os
from pathlib import Path

import networkx as nx

from walk_log import WALK_LOG


# ============================================================
# BASE DIRECTORY
# ============================================================

BASE_DIR = Path(__file__).resolve().parent


# ============================================================
# PIPER VOICE MODEL
# ============================================================

PIPER_MODEL = (
    BASE_DIR
    / "piper_voice"
    / "en_US-lessac-medium.onnx"
)


# ============================================================
# ACTIVE ROUTE FILE
# ============================================================

ACTIVE_ROUTE_FILE = (
    BASE_DIR
    / "active_route.json"
)


# ============================================================
# OBSTACLE DETECTION SCRIPT
# ============================================================

OBSTACLE_DETECTION_SCRIPT = (
    BASE_DIR
    / "obstacle_detection.py"
)


# ============================================================
# 1. AUTOMATICALLY BUILD THE NODE-EDGE GRAPH
# ============================================================

G = nx.Graph()


for source, destination, steps, direction in WALK_LOG:

    G.add_edge(
        source,
        destination,
        steps=steps,
        direction=direction,
        weight=steps if steps is not None else 1
    )


# ============================================================
# 2. EXPORT GENERATED MAP AS JSON
# ============================================================

map_data = {
    "nodes": [
        {
            "id": node
        }
        for node in G.nodes()
    ],

    "edges": [

        {
            "from": u,
            "to": v,
            "steps": data["steps"],
            "direction": data["direction"]
        }

        for u, v, data in G.edges(data=True)
    ]
}


with open(
    BASE_DIR / "department_map.json",
    "w",
    encoding="utf-8"
) as f:

    json.dump(
        map_data,
        f,
        indent=4
    )


# ============================================================
# 3. GENERATED VISUAL INDOOR MAP
# ============================================================

def _draw_map():
    """Draw department_map.png (slow: only run when it is out of date)."""

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    pos = nx.spring_layout(
        G,
        seed=42
    )


    plt.figure(
        figsize=(16, 9)
    )


    node_colors = [

        "#f4a623"
        if node == "Faculty Room"
        else "#b7cedb"

        for node in G.nodes()
    ]


    nx.draw_networkx_nodes(
        G,
        pos,
        node_size=1550,
        node_color=node_colors,
        edgecolors="#527489",
        linewidths=1.3
    )


    nx.draw_networkx_edges(
        G,
        pos,
        width=1.7,
        edge_color="#8b8b8b"
    )


    nx.draw_networkx_labels(
        G,
        pos,
        font_size=8.5,
        font_weight="bold"
    )


    edge_labels = {}


    for u, v, data in G.edges(data=True):

        if data["steps"] is None:

            edge_labels[
                (u, v)
            ] = "opposite"

        else:

            edge_labels[
                (u, v)
            ] = (
                f"{data['steps']} steps\n"
                f"({data['direction']})"
            )


    nx.draw_networkx_edge_labels(
        G,
        pos,
        edge_labels=edge_labels,
        font_size=7.5,
        label_pos=0.5
    )


    plt.title(
        "Auto-Generated Indoor Node-Edge Map — Department Building",
        fontsize=16,
        pad=20
    )


    plt.axis("off")
    plt.margins(0.12)
    plt.tight_layout()


    plt.savefig(
        BASE_DIR / "department_map.png",
        dpi=220,
        bbox_inches="tight"
    )


    plt.close()


_MAP_PNG = BASE_DIR / "department_map.png"

_map_is_stale = (
    not _MAP_PNG.exists()
    or _MAP_PNG.stat().st_mtime < (BASE_DIR / "walk_log.py").stat().st_mtime
    or _MAP_PNG.stat().st_mtime < Path(__file__).stat().st_mtime
)

if _map_is_stale:
    _draw_map()


# ============================================================
# 4. REVERSE DIRECTION FUNCTION
# ============================================================

def get_reverse_direction(direction):

    reverse_directions = {

        "left": "right",

        "right": "left",

        "straight": "straight",

        "opposite": "opposite"
    }

    return reverse_directions.get(
        direction.lower(),
        direction
    )


# ============================================================
# 5. TEXT-TO-SPEECH USING PIPER
# ============================================================

def speak(text):

    output_file = (
        BASE_DIR
        / "navigation_voice.wav"
    )


    command = [

        "piper",

        "-m",
        str(PIPER_MODEL),

        "-f",
        str(output_file)
    ]


    subprocess.run(

        command,

        input=text,

        text=True,

        check=True
    )


    subprocess.run(

        [
            "powershell",
            "-c",
            f'(New-Object Media.SoundPlayer "{output_file}").PlaySync()'
        ],

        check=True
    )


# ============================================================
# 6. SHORTEST PATH AND NAVIGATION INSTRUCTIONS
# ============================================================

def get_route(
    start,
    destination
):

    path = nx.shortest_path(

        G,

        start,

        destination,

        weight="weight"
    )


    total_steps = nx.shortest_path_length(

        G,

        start,

        destination,

        weight="weight"
    )


    instructions = []


    for current, nxt in zip(
        path,
        path[1:]
    ):

        edge = G[current][nxt]


        if edge["steps"] is None:

            instruction = (

                f"You are near {current}. "

                f"Note {nxt} as an opposite-side landmark."
            )


        else:

            travel_direction = edge["direction"]


            # ------------------------------------------------
            # Determine original WALK_LOG direction
            # ------------------------------------------------

            found_direction = False


            for (
                source,
                destination_node,
                steps,
                direction
            ) in WALK_LOG:


                if (

                    source == current

                    and

                    destination_node == nxt
                ):

                    travel_direction = direction

                    found_direction = True

                    break


                elif (

                    source == nxt

                    and

                    destination_node == current
                ):

                    travel_direction = (
                        get_reverse_direction(
                            direction
                        )
                    )

                    found_direction = True

                    break


            # ------------------------------------------------
            # Additional reverse relationship check
            # ------------------------------------------------

            if not found_direction:

                for (
                    source,
                    destination_node,
                    steps,
                    direction
                ) in WALK_LOG:


                    if (

                        source == nxt

                        and

                        destination_node == current
                    ):

                        travel_direction = (
                            get_reverse_direction(
                                direction
                            )
                        )

                        break


            instruction = (

                f"Go {travel_direction} for "

                f"{edge['steps']} steps. "

                f"You will reach {nxt}."
            )


        instructions.append(
            instruction
        )


    return (
        path,
        total_steps,
        instructions
    )


# ============================================================
# 7. SAVE ACTIVE ROUTE
# ============================================================

def save_active_route(
    start,
    destination,
    path,
    total_steps,
    instructions
):

    route_data = {

        "start": start,

        "destination": destination,

        "path": path,

        "total_steps": total_steps,

        "instructions": instructions,

        "current_instruction_index": 0
    }


    with open(
        ACTIVE_ROUTE_FILE,
        "w",
        encoding="utf-8"
    ) as f:

        json.dump(
            route_data,
            f,
            indent=4
        )


    print()
    print(
        "Active route saved:"
    )

    print(
        ACTIVE_ROUTE_FILE
    )


# ============================================================
# 8. START ROUTE-AWARE OBSTACLE DETECTION
# ============================================================

def start_obstacle_navigation():

    if not OBSTACLE_DETECTION_SCRIPT.exists():

        print()
        print(
            "ERROR: obstacle_detection.py was not found."
        )

        print(
            "Expected:"
        )

        print(
            OBSTACLE_DETECTION_SCRIPT
        )

        return


    print()
    print(
        "Starting obstacle-aware navigation..."
    )

    print()


    python_executable = (
        Path(os.sys.executable)
    )


    command = [

        str(python_executable),

        str(OBSTACLE_DETECTION_SCRIPT)
    ]


    try:

        subprocess.run(
            command,
            check=True
        )


    except subprocess.CalledProcessError as error:

        print()
        print(
            "Obstacle navigation stopped."
        )

        print(
            f"Process exit code: {error.returncode}"
        )


# ============================================================
# 9. MAIN NAVIGATION PROGRAM
# ============================================================

if __name__ == "__main__":

    print()
    print(
        "=========================================="
    )

    print(
        "       INDOOR NAVIGATION SYSTEM"
    )

    print(
        "=========================================="
    )

    print()

    print(
        "Indoor map generated successfully."
    )

    print(
        "Total nodes:",
        G.number_of_nodes()
    )

    print(
        "Total edges:",
        G.number_of_edges()
    )


    # --------------------------------------------------------
    # Available locations
    # --------------------------------------------------------

    print()
    print(
        "Available locations:"
    )


    for node in G.nodes():

        print(
            "-",
            node
        )


    # --------------------------------------------------------
    # Case-insensitive lookup
    # --------------------------------------------------------

    location_lookup = {

        node.lower(): node

        for node in G.nodes()
    }


    # --------------------------------------------------------
    # Current location
    # --------------------------------------------------------

    start_input = input(

        "\nEnter your current location: "

    ).strip().lower()


    # --------------------------------------------------------
    # Destination
    # --------------------------------------------------------

    destination_input = input(

        "Enter your destination: "

    ).strip().lower()


    # --------------------------------------------------------
    # Convert to original node names
    # --------------------------------------------------------

    start = location_lookup.get(
        start_input
    )


    destination = location_lookup.get(
        destination_input
    )


    # --------------------------------------------------------
    # Validation
    # --------------------------------------------------------

    if start is None:

        print()
        print(
            "Invalid current location."
        )


    elif destination is None:

        print()
        print(
            "Invalid destination."
        )


    elif start == destination:

        print()
        print(
            "You are already at the destination."
        )

        speak(
            "You are already at the destination."
        )


    else:

        # ----------------------------------------------------
        # Calculate route
        # ----------------------------------------------------

        path, total_steps, instructions = get_route(

            start,

            destination
        )


        # ----------------------------------------------------
        # Display route
        # ----------------------------------------------------

        print()

        print(
            "Route:",
            start,
            "->",
            destination
        )


        print(
            "Path:",
            " -> ".join(path)
        )


        print(
            "Total steps:",
            total_steps
        )


        print()

        print(
            "Turn-by-turn instructions:"
        )


        for index, instruction in enumerate(
            instructions,
            start=1
        ):

            print(
                f"{index}. {instruction}"
            )


        # ----------------------------------------------------
        # Save route for obstacle detection
        # ----------------------------------------------------

        save_active_route(

            start,

            destination,

            path,

            total_steps,

            instructions
        )


        # ----------------------------------------------------
        # Start obstacle-aware navigation
        # ----------------------------------------------------

        start_obstacle_navigation()


        print()

        print(
            "Navigation session completed."
        )