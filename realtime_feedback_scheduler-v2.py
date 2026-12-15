import copy
import re
from collections import deque


TIME_QUANTUM = 4       # Time slice for Queue 1 (Round Robin)
SLACK_THRESHOLD = 2    # Promote to Queue 0 if slack time <= 2 ms
AGING_LIMIT = 15       # Promote from Queue 2 to Queue 1 after waiting 15 ms


class Process:
    VALID_TASK_TYPES = {"REAL_TIME", "INTERACTIVE", "BACKGROUND"}

    def __init__(self, pid, arrival_time, burst_time, task_type, deadline=None):
        if arrival_time < 0:
            raise ValueError(f"Arrival time for {pid} must be >= 0 (got {arrival_time}).")
        if burst_time <= 0:
            raise ValueError(f"Burst time for {pid} must be > 0 (got {burst_time}).")
        if deadline is not None and deadline <= arrival_time:
            raise ValueError(
                f"Deadline for {pid} must be > arrival_time ({arrival_time}, got {deadline})."
            )

        normalized_type = task_type.strip().upper()
        if normalized_type not in self.VALID_TASK_TYPES:
            raise ValueError(
                f"Invalid task_type '{task_type}' for {pid}. "
                f"Expected one of {sorted(self.VALID_TASK_TYPES)}."
            )

        self.pid = pid
        self.arrival_time = arrival_time
        self.burst_time = burst_time
        self.remaining_time = burst_time
        self.task_type = normalized_type
        self.deadline = deadline             # None if process has no deadline

        # Assign initial queue based on task type
        if self.task_type == "REAL_TIME":
            self.current_queue = 0
        elif self.task_type == "INTERACTIVE":
            self.current_queue = 1
        else:
            self.current_queue = 2

        # Tracking variables for scheduling and metrics
        self.start_time = -1
        self.completion_time = 0
        self.turnaround_time = 0
        self.waiting_time = 0
        self.response_time = 0
        self.quantum_used = 0
        self.q2_wait_time = 0
        self.deadline_met = None



# PRESET WORKLOADS FOR QUICK TESTING & VIVA DEMOS

def load_preset_mixed():
    """Demo 1: Shows Preemption, Slack Promotion, Quantum Demotion & Deadline Met."""
    return [
        Process("P1", 0, 7, "INTERACTIVE", None),
        Process("P2", 2, 3, "REAL_TIME", 6),
        Process("P3", 3, 5, "BACKGROUND", None),
        Process("P4", 4, 4, "INTERACTIVE", 11),
        Process("P5", 9, 2, "REAL_TIME", 12),
    ]


def load_preset_aging():
    """Demo 2: Stress test showing Starvation Prevention (Aging) & Deadline Miss."""
    return [
        Process("P1", 0, 18, "INTERACTIVE", None),
        Process("P2", 1, 4, "BACKGROUND", None),
        Process("P3", 5, 6, "REAL_TIME", 10),
        Process("P4", 8, 5, "INTERACTIVE", None),
    ]



# GUIDED MANUAL INPUT & EDIT FUNCTIONS

BACK_SIGNAL = object()
TASK_TYPE_MAP = {"1": "REAL_TIME", "2": "INTERACTIVE", "3": "BACKGROUND"}


def next_available_pid(processes):
    """Generate the next sequential PID (e.g., P4 after P1..P3)."""
    max_num = 0
    for p in processes:
        match = re.fullmatch(r"P(\d+)", str(p.pid).strip(), re.IGNORECASE)
        if match:
            max_num = max(max_num, int(match.group(1)))
    return f"P{max_num + 1}"


def find_process_index(processes, raw_pid):
    """Find a process index by PID ('P1' or '1'). Returns None if not found."""
    target = raw_pid.strip().upper()
    if target.isdigit():
        target = f"P{target}"
    for idx, proc in enumerate(processes):
        if proc.pid.upper() == target:
            return idx
    return None


def prompt_int(prompt_text, min_val=None, allow_back=False):
    """Prompt for an integer >= min_val, optionally returning BACK_SIGNAL on 'b'."""
    while True:
        raw = input(prompt_text).strip()
        if allow_back and raw.lower() in {"b", "back"}:
            return BACK_SIGNAL
        try:
            val = int(raw)
            if min_val is not None and val < min_val:
                print(f"     [!] Value must be >= {min_val}.")
                continue
            return val
        except ValueError:
            print("     [!] Please enter a valid integer.")


def prompt_task_type(allow_back=False):
    """Prompt for task type (1/2/3), optionally returning BACK_SIGNAL on 'b'."""
    while True:
        raw = input("  3. Task Type    (enter 1, 2, or 3, or 'b' to go back): ").strip()
        if allow_back and raw.lower() in {"b", "back"}:
            return BACK_SIGNAL
        if raw in TASK_TYPE_MAP:
            return TASK_TYPE_MAP[raw]
        print("     [!] Invalid choice. Please type 1, 2, or 3.")


def prompt_deadline(arrival, burst, task_type, allow_back=False):
    """Prompt for an optional/required deadline > arrival."""
    while True:
        if task_type == "REAL_TIME":
            print("     (Real-Time tasks require a completion deadline)")
        else:
            while True:
                ans = input("  4. Set a Deadline for this task? (y/n, or 'b' to go back): ").strip().lower()
                if allow_back and ans in {"b", "back"}:
                    return BACK_SIGNAL
                if ans in {"y", "yes"}:
                    break
                if ans in {"n", "no"}:
                    return None
                print("     [!] Please enter 'y' or 'n'.")

        min_suggested = arrival + burst
        dl = prompt_int(
            f"     Enter Deadline (must be > {arrival}, suggested >= {min_suggested}, or 'b' to go back): ",
            min_val=arrival + 1,
            allow_back=allow_back,
        )
        if dl is BACK_SIGNAL:
            if task_type == "REAL_TIME":
                return BACK_SIGNAL
            continue
        return dl


def prompt_single_process(pid, allow_cancel_at_start=False):
    """Collect fields for a single Process with 'b' step-back support."""
    print(f"\n--- Enter Details for Process {pid} (type 'b' at any step to go back) ---")
    arrival = None
    burst = None
    task_type = None
    deadline = None
    step = 0

    while step < 4:
        if step == 0:
            hint = ", or 'b' to cancel" if allow_cancel_at_start else ""
            val = prompt_int(
                f"  1. Arrival Time (when {pid} arrives, e.g., 0{hint}): ",
                min_val=0,
                allow_back=allow_cancel_at_start,
            )
            if val is BACK_SIGNAL:
                return None
            arrival = val
            step = 1
        elif step == 1:
            val = prompt_int(
                "  2. Burst Time   (CPU time needed in ms, e.g., 5, or 'b' to go back): ",
                min_val=1,
                allow_back=True,
            )
            if val is BACK_SIGNAL:
                step = 0
                continue
            burst = val
            step = 2
        elif step == 2:
            val = prompt_task_type(allow_back=True)
            if val is BACK_SIGNAL:
                step = 1
                continue
            task_type = val
            step = 3
        elif step == 3:
            val = prompt_deadline(arrival, burst, task_type, allow_back=True)
            if val is BACK_SIGNAL:
                step = 2
                continue
            deadline = val
            step = 4

    return Process(pid, arrival, burst, task_type, deadline)


def edit_process_dialog(proc):
    """Interactive menu to edit one or all fields of an existing Process."""
    while True:
        dl_text = f"{proc.deadline} ms" if proc.deadline is not None else "None"
        print(f"\n--- Editing {proc.pid} ---")
        print(f"  [1] Arrival Time : {proc.arrival_time} ms")
        print(f"  [2] Burst Time   : {proc.burst_time} ms")
        print(f"  [3] Task Type    : {proc.task_type} (Queue {proc.current_queue})")
        print(f"  [4] Deadline     : {dl_text}")
        print("  [5] Re-enter All Fields for this Process")
        print("  [0] Done Editing")

        choice = input("Select field to edit [0-5]: ").strip()

        if choice == "1":
            val = prompt_int(
                f"  New Arrival Time (current={proc.arrival_time}, or 'b' to cancel): ",
                min_val=0,
                allow_back=True,
            )
            if val is BACK_SIGNAL:
                continue
            new_dl = proc.deadline
            if new_dl is not None and new_dl <= val:
                print(f"  [!] Existing deadline ({new_dl} ms) must be > new arrival ({val} ms). Please update deadline.")
                dl_res = prompt_deadline(val, proc.burst_time, proc.task_type, allow_back=True)
                if dl_res is BACK_SIGNAL:
                    continue
                new_dl = dl_res
            proc = Process(proc.pid, val, proc.burst_time, proc.task_type, new_dl)
            print(f"  --> Updated {proc.pid} arrival time!")

        elif choice == "2":
            val = prompt_int(
                f"  New Burst Time (current={proc.burst_time}, or 'b' to cancel): ",
                min_val=1,
                allow_back=True,
            )
            if val is BACK_SIGNAL:
                continue
            proc = Process(proc.pid, proc.arrival_time, val, proc.task_type, proc.deadline)
            print(f"  --> Updated {proc.pid} burst time!")

        elif choice == "3":
            print("  Task Types: [1] REAL_TIME | [2] INTERACTIVE | [3] BACKGROUND")
            new_type = prompt_task_type(allow_back=True)
            if new_type is BACK_SIGNAL:
                continue
            new_dl = proc.deadline
            if new_type == "REAL_TIME" and new_dl is None:
                dl_res = prompt_deadline(proc.arrival_time, proc.burst_time, new_type, allow_back=True)
                if dl_res is BACK_SIGNAL:
                    continue
                new_dl = dl_res
            proc = Process(proc.pid, proc.arrival_time, proc.burst_time, new_type, new_dl)
            print(f"  --> Updated {proc.pid} task type!")

        elif choice == "4":
            dl_res = prompt_deadline(proc.arrival_time, proc.burst_time, proc.task_type, allow_back=True)
            if dl_res is BACK_SIGNAL:
                continue
            proc = Process(proc.pid, proc.arrival_time, proc.burst_time, proc.task_type, dl_res)
            print(f"  --> Updated {proc.pid} deadline!")

        elif choice == "5":
            updated = prompt_single_process(proc.pid, allow_cancel_at_start=True)
            if updated is not None:
                proc = updated
                print(f"  --> Re-entered all fields for {proc.pid}!")

        elif choice == "0":
            return proc
        else:
            print("  [!] Invalid option. Enter 0-5.")


def review_and_edit_processes(processes):
    """Allow the user to review, edit, add, or delete processes before running."""
    while True:
        print_input_table(processes, "Review & Confirm Workload")
        print("  [1] Run Simulation")
        print("  [2] Edit a Process (fix Arrival, Burst, Type, or Deadline)")
        print("  [3] Add Another Process")
        print("  [4] Delete a Process")
        print("  [0] Cancel & Return to Main Menu")
        print("-" * 80)

        action = input("Select an option [0-4]: ").strip()

        if action == "1":
            return processes
        elif action == "2":
            raw_pid = input("Enter PID to edit (e.g., P1 or 1): ")
            idx = find_process_index(processes, raw_pid)
            if idx is None:
                print("  [!] Process not found.")
                continue
            processes[idx] = edit_process_dialog(processes[idx])
        elif action == "3":
            new_pid = next_available_pid(processes)
            new_proc = prompt_single_process(new_pid, allow_cancel_at_start=True)
            if new_proc is not None:
                processes.append(new_proc)
                print(f"  --> Added {new_proc.pid} successfully!")
        elif action == "4":
            if len(processes) <= 1:
                print("  [!] Cannot delete the only remaining process. Edit it or press [0] to cancel.")
                continue
            raw_pid = input("Enter PID to delete (e.g., P2 or 2): ")
            idx = find_process_index(processes, raw_pid)
            if idx is None:
                print("  [!] Process not found.")
                continue
            removed = processes.pop(idx)
            print(f"  --> Deleted {removed.pid}.")
        elif action == "0":
            return None
        else:
            print("  [!] Invalid choice. Enter 0-4.")


def get_manual_processes():
    processes = []
    print("\n" + "-" * 75)
    print("CUSTOM PROCESS SETUP (Follow the step-by-step prompts)")
    print("-" * 75)

    n = prompt_int("How many processes do you want to simulate? (e.g., 3): ", min_val=1)

    print("\nTask Type Guide:")
    print("  [1] REAL_TIME   -> Starts in Queue 0 (Highest Priority, Preemptive SRTF)")
    print("  [2] INTERACTIVE -> Starts in Queue 1 (Medium Priority, Round Robin q=4)")
    print("  [3] BACKGROUND  -> Starts in Queue 2 (Lowest Priority, FCFS)")

    for i in range(1, n + 1):
        pid = f"P{i}"
        proc = prompt_single_process(pid)
        processes.append(proc)
        print(f"  --> Added {pid} successfully!")

    return review_and_edit_processes(processes)


def pid_sort_key(pid):
    """Return a natural sort key so 'P2' sorts before 'P10'."""
    match = re.fullmatch(r"([A-Za-z_]*)(\d+)", str(pid).strip())
    if match:
        return (0, match.group(1), int(match.group(2)), str(pid))
    return (1, str(pid), 0, str(pid))



# CORE REAL-TIME FEEDBACK SCHEDULING ENGINE

def run_scheduler(process_list):
    processes = copy.deepcopy(process_list)
    total_processes = len(processes)
    completed = []

    q0 = []           # Queue 0: Highest Priority (Preemptive SRTF / Priority)
    q1 = deque()      # Queue 1: Medium Priority (Round Robin, q = 4)
    q2 = deque()      # Queue 2: Lowest Priority (FCFS)

    not_arrived = sorted(processes, key=lambda p: (p.arrival_time, pid_sort_key(p.pid)))

    current_time = 0
    prev_pid = None
    last_proc_pid = None
    just_demoted = False
    context_switches = 0
    gantt_chart = []
    logs = []

    while len(completed) < total_processes:
        # Step 1: Admit newly arrived processes into their initial queues
        while not_arrived and not_arrived[0].arrival_time <= current_time:
            proc = not_arrived.pop(0)
            if proc.current_queue == 0:
                q0.append(proc)
            elif proc.current_queue == 1:
                q1.append(proc)
            else:
                q2.append(proc)
            logs.append(
                f"[t={current_time:02d}] ARRIVE  : {proc.pid} ({proc.task_type}, Burst={proc.burst_time}ms, "
                f"Deadline={proc.deadline if proc.deadline is not None else 'None'}) -> Queue {proc.current_queue}"
            )

        # Step 2: Check Slack Time for feasible processes in Q1 and Q2 (Dynamic Real-Time Promotion)
        for queue in (q1, q2):
            for p in list(queue):
                if p.deadline is not None:
                    slack = (p.deadline - current_time) - p.remaining_time
                    if 0 <= slack <= SLACK_THRESHOLD:
                        queue.remove(p)
                        p.current_queue = 0
                        p.quantum_used = 0
                        p.q2_wait_time = 0
                        q0.append(p)
                        logs.append(
                            f"[t={current_time:02d}] PROMOTE : {p.pid} urgency high (Slack={slack} <= {SLACK_THRESHOLD}) -> Moved to Queue 0"
                        )

        # Step 3: Select next process to execute from highest non-empty queue
        running_proc = None
        if q0:
            q0.sort(
                key=lambda p: (
                    p.remaining_time,
                    p.deadline is None,
                    p.deadline if p.deadline is not None else 0,
                    p.arrival_time,
                    pid_sort_key(p.pid),
                )
            )
            running_proc = q0[0]
        elif q1:
            running_proc = q1[0]
        elif q2:
            running_proc = q2[0]

        # Handle CPU idle state if no process is ready
        if running_proc is None:
            if not gantt_chart or gantt_chart[-1][0] != "IDLE":
                gantt_chart.append(["IDLE", current_time, current_time + 1])
            else:
                gantt_chart[-1][2] += 1
            prev_pid = "IDLE"
            just_demoted = False
            current_time += 1
            continue

        # Detect Context Switch (including across IDLE gaps) and Preemption
        if last_proc_pid is not None and last_proc_pid != running_proc.pid:
            context_switches += 1
            if prev_pid != "IDLE":
                prev_obj = next((x for x in (q0 + list(q1) + list(q2)) if x.pid == prev_pid), None)
                if prev_obj is not None and not just_demoted:
                    logs.append(
                        f"[t={current_time:02d}] PREEMPT : {prev_pid} paused; {running_proc.pid} (Queue {running_proc.current_queue}) took CPU"
                    )

        just_demoted = False

        # Record first response time
        if running_proc.start_time == -1:
            running_proc.start_time = current_time
            running_proc.response_time = current_time - running_proc.arrival_time

        # Update Gantt Chart timeline
        if not gantt_chart or gantt_chart[-1][0] != running_proc.pid:
            gantt_chart.append([running_proc.pid, current_time, current_time + 1])
        else:
            gantt_chart[-1][2] += 1

        # Execute process for 1 clock tick
        running_proc.remaining_time -= 1
        if running_proc.current_queue == 1:
            running_proc.quantum_used += 1
        elif running_proc.current_queue == 2:
            # Reset consecutive wait counter while the process is actively using the CPU
            running_proc.q2_wait_time = 0

        current_time += 1
        prev_pid = running_proc.pid
        last_proc_pid = running_proc.pid

        # Step 4: Post-tick check (Completion or Round Robin Quantum Expiry)
        if running_proc.remaining_time == 0:
            running_proc.completion_time = current_time
            running_proc.turnaround_time = running_proc.completion_time - running_proc.arrival_time
            running_proc.waiting_time = running_proc.turnaround_time - running_proc.burst_time

            if running_proc.deadline is not None:
                running_proc.deadline_met = running_proc.completion_time <= running_proc.deadline
                status_text = "MET" if running_proc.deadline_met else "MISSED"
                logs.append(
                    f"[t={current_time:02d}] FINISH  : {running_proc.pid} completed (Deadline {running_proc.deadline}ms -> {status_text})"
                )
            else:
                logs.append(f"[t={current_time:02d}] FINISH  : {running_proc.pid} completed")

            if running_proc in q0:
                q0.remove(running_proc)
            elif running_proc in q1:
                q1.remove(running_proc)
            elif running_proc in q2:
                q2.remove(running_proc)

            completed.append(running_proc)

        elif running_proc.current_queue == 1 and running_proc.quantum_used == TIME_QUANTUM:
            q1.popleft()
            running_proc.current_queue = 2
            running_proc.quantum_used = 0
            running_proc.q2_wait_time = 0
            q2.append(running_proc)
            just_demoted = True
            logs.append(
                f"[t={current_time:02d}] DEMOTE  : {running_proc.pid} used full quantum ({TIME_QUANTUM}ms) -> Moved to Queue 2"
            )

        # Update aging counters for processes that waited in Queue 2 during this tick
        for p in list(q2):
            if p.pid != running_proc.pid:
                p.q2_wait_time += 1
                if p.q2_wait_time >= AGING_LIMIT:
                    q2.remove(p)
                    p.current_queue = 1
                    p.q2_wait_time = 0
                    p.quantum_used = 0
                    q1.append(p)
                    logs.append(
                        f"[t={current_time:02d}] AGING   : {p.pid} waited {AGING_LIMIT}ms in Queue 2 -> Promoted to Queue 1"
                    )

    completed.sort(key=lambda p: pid_sort_key(p.pid))
    return completed, gantt_chart, logs, context_switches


# DISPLAY & FORMATTING FUNCTIONS

def print_input_table(process_list, title):
    print("\n" + "=" * 80)
    print(f"STEP 1: INPUT WORKLOAD SUMMARY ({title})")
    print("=" * 80)
    print(f"{'PID':<6} {'Task Type':<14} {'Arrival':<10} {'Burst':<8} {'Deadline':<10} {'Initial Queue':<15}")
    print("-" * 80)
    for p in process_list:
        dl_str = f"{p.deadline} ms" if p.deadline is not None else "None"
        q_name = f"Queue {p.current_queue}"
        print(f"{p.pid:<6} {p.task_type:<14} {p.arrival_time:<10} {p.burst_time:<8} {dl_str:<10} {q_name:<15}")
    print("=" * 80)


def print_results(completed, logs, context_switches):
    print("\n" + "=" * 80)
    print("STEP 2: LIVE FEEDBACK & SCHEDULING EVENT LOGS")
    print("=" * 80)
    for entry in logs:
        print(entry)

    print("\n" + "=" * 95)
    print("STEP 3: PROCESS PERFORMANCE METRICS TABLE")
    print("=" * 95)
    header = (
        f"{'PID':<5} {'Type':<12} {'Arrival':<8} {'Burst':<6} {'Deadline':<9} "
        f"{'CT':<5} {'TAT':<5} {'WT':<5} {'RT':<5} {'Deadline Status':<15}"
    )
    print(header)
    print("-" * 95)

    total_tat = 0
    total_wt = 0
    total_rt = 0
    dl_tasks = 0
    dl_missed = 0

    for p in completed:
        total_tat += p.turnaround_time
        total_wt += p.waiting_time
        total_rt += p.response_time

        dl_str = str(p.deadline) if p.deadline is not None else "N/A"
        if p.deadline is None:
            status = "N/A"
        else:
            dl_tasks += 1
            if p.deadline_met:
                status = "MET"
            else:
                status = "MISSED"
                dl_missed += 1

        print(
            f"{p.pid:<5} {p.task_type:<12} {p.arrival_time:<8} {p.burst_time:<6} {dl_str:<9} "
            f"{p.completion_time:<5} {p.turnaround_time:<5} {p.waiting_time:<5} {p.response_time:<5} {status:<15}"
        )

    print("-" * 95)
    print("Legend: CT = Completion Time | TAT = Turnaround Time | WT = Waiting Time | RT = Response Time")

    n = len(completed)
    if n == 0:
        print("\nSYSTEM SUMMARY KPIs:")
        print("  * No processes to simulate.")
        print("=" * 95)
        return

    avg_tat = total_tat / n
    avg_wt = total_wt / n
    avg_rt = total_rt / n
    miss_rate = (dl_missed / dl_tasks * 100) if dl_tasks > 0 else 0.0

    print("\nSYSTEM SUMMARY KPIs:")
    print(f"  * Average Turnaround Time (ATAT) : {avg_tat:.2f} ms")
    print(f"  * Average Waiting Time (AWT)     : {avg_wt:.2f} ms")
    print(f"  * Average Response Time (ART)    : {avg_rt:.2f} ms")
    print(f"  * Total Context Switches         : {context_switches}")
    print(f"  * Deadline Miss Rate             : {miss_rate:.2f}% ({dl_missed}/{dl_tasks} deadline tasks missed)")
    print("=" * 95)


def print_gantt_chart(gantt_chart):
    print("\n" + "=" * 80)
    print("STEP 4: ASCII GANTT CHART (CPU EXECUTION TIMELINE)")
    print("=" * 80)

    if not gantt_chart:
        print("  * No execution timeline to display.")
        print("=" * 80)
        return

    bar = "|"
    timeline = "0"
    for pid, start, end in gantt_chart:
        block = f" {pid} ({start}-{end}) "
        bar += block + "|"
        timeline += " " * (len(block) + 1 - len(str(end))) + str(end)

    print(bar)
    print(timeline)
    print("=" * 80)


def print_help_guide():
    print("\n" + "=" * 80)
    print("HOW THIS SCHEDULER WORKS (QUICK HELP & ALGORITHM GUIDE)")
    print("=" * 80)
    print("1. THREE-QUEUE ARCHITECTURE:")
    print("   * Queue 0 (Highest): Preemptive SRTF / Priority -> For urgent REAL_TIME tasks.")
    print("   * Queue 1 (Medium) : Round Robin (Quantum = 4ms) -> For INTERACTIVE tasks.")
    print("   * Queue 2 (Lowest) : FCFS (First-Come First-Served) -> For BACKGROUND tasks.")
    print("\n2. DYNAMIC FEEDBACK RULES:")
    print("   * Slack Promotion  : If (Deadline - Current Time - Remaining Burst) <= 2ms,")
    print("                        the task jumps to Queue 0 immediately to avoid missing deadline.")
    print("   * Quantum Demotion : If a Queue 1 task uses all 4ms and still needs CPU,")
    print("                        it is demoted to Queue 2.")
    print("   * Aging Promotion  : If a Queue 2 task waits 15ms without running,")
    print("                        it is promoted back to Queue 1 to prevent starvation.")
    print("\n3. HOW TO RUN A SIMULATION:")
    print("   * Pick [1] or [2] from the main menu for instant pre-loaded test cases,")
    print("     or pick [3] to enter your own processes step-by-step.")
    print("=" * 80)



# INTERACTIVE MAIN MENU


def main():
    try:
        while True:
            print("\n" + "=" * 80)
            print("            REAL-TIME FEEDBACK SCHEDULER (OS CLI SIMULATOR)")
            print("   Combines: Preemptive SRTF (Q0) | Round Robin (Q1) | FCFS (Q2)")
            print("=" * 80)
            print("  [1] Quick Demo 1 : Mixed Workload (Preemption, Promotion & Demotion)")
            print("  [2] Quick Demo 2 : Stress Test (Aging & Deadline Miss Detection)")
            print("  [3] Custom Mode  : Enter Your Own Processes Step-by-Step")
            print("  [4] Help Guide   : View Queue Rules & How to Use This Program")
            print("  [0] Exit         : Close the Simulator")
            print("-" * 80)

            choice = input("Select an option [0-4]: ").strip()

            if choice == "1":
                procs = load_preset_mixed()
                title = "Quick Demo 1 - Mixed Workload"
            elif choice == "2":
                procs = load_preset_aging()
                title = "Quick Demo 2 - Aging & Stress Test"
            elif choice == "3":
                procs = get_manual_processes()
                if procs is None:
                    continue
                title = "Custom User Workload"
            elif choice == "4":
                print_help_guide()
                input("\nPress [Enter] to return to the Main Menu...")
                continue
            elif choice == "0":
                print("\nThank you for using the Real-Time Feedback Scheduler. Goodbye!")
                break
            else:
                print("\n  [!] Invalid selection. Please enter 1, 2, 3, 4, or 0.")
                continue

            # Show input summary first, then run simulation and display all 4 steps
            print_input_table(procs, title)
            completed, gantt, logs, switches = run_scheduler(procs)
            print_results(completed, logs, switches)
            print_gantt_chart(gantt)

            input("\nSimulation complete! Press [Enter] to return to the Main Menu...")
    except (EOFError, KeyboardInterrupt):
        print("\n\nInput interrupted. Exiting Real-Time Feedback Scheduler. Goodbye!")


if __name__ == "__main__":
    main()
